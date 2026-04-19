from __future__ import annotations
import json
import time
from typing import Callable
from google import genai
from google.genai import types

from . import config
from .models import Prospect, Offer, Email, Sequence, ProspectError
from .errors import APICallError, JSONParseError, PipelineError
from . import prompts


class SequencePipeline:
    def __init__(self, client: genai.Client, offer: Offer):
        self.client = client
        self.offer = offer
        self._call1_system = prompts.build_call1_system(offer)
        self._call2_system = prompts.build_call2_system(offer)

    def generate(self, prospect: Prospect) -> Sequence:
        strategy = self._call_research_strategy(prospect)
        emails_raw = self._call_copywriting(strategy, prospect)
        emails_final = self._call_compliance(emails_raw)
        return Sequence(prospect=prospect, emails=emails_final)

    # ─── Call 1: Research + Strategy ───────────────────────────────────────

    def _call_research_strategy(self, prospect: Prospect) -> dict:
        user_msg = prompts.build_call1_user(prospect)
        raw = self._generate(
            model=config.MODEL_STRATEGY,
            system=self._call1_system,
            user=user_msg,
            max_tokens=1500,
            temperature=0.3,
            call_num=1,
            prospect=prospect,
        )
        return self._parse_json(raw, dict, call_num=1, prospect=prospect)

    # ─── Call 2: Copywriting ───────────────────────────────────────────────

    def _call_copywriting(self, strategy: dict, prospect: Prospect) -> list:
        user_msg = prompts.build_call2_user(strategy, prospect)
        raw = self._generate(
            model=config.MODEL_COPYWRITING,
            system=self._call2_system,
            user=user_msg,
            max_tokens=4000,
            temperature=0.7,
            call_num=2,
            prospect=prospect,
            thinking_budget=8000,
        )
        return self._parse_json(raw, list, call_num=2, prospect=prospect)

    # ─── Call 3: Compliance Review ─────────────────────────────────────────

    def _call_compliance(self, emails: list) -> list[Email]:
        user_msg = prompts.build_call3_user(emails, self.offer)
        raw = self._generate(
            model=config.MODEL_COMPLIANCE,
            system=prompts.CALL3_SYSTEM,
            user=user_msg,
            max_tokens=4000,
            temperature=0.1,
            call_num=3,
            prospect=None,
        )
        data = self._parse_json(raw, list, call_num=3, prospect=None)
        return [self._to_email(item) for item in data]

    # ─── Helpers ───────────────────────────────────────────────────────────

    def _generate(
        self,
        model: str,
        system: str,
        user: str,
        max_tokens: int,
        temperature: float,
        call_num: int,
        prospect: Prospect | None,
        thinking_budget: int | None = None,
        retry: bool = True,
    ) -> str:
        pname = f"{prospect.first_name} @ {prospect.company_name}" if prospect else "compliance"

        cfg_kwargs: dict = dict(
            system_instruction=system,
            response_mime_type="application/json",
            max_output_tokens=max_tokens,
            temperature=temperature,
        )
        if thinking_budget:
            cfg_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=thinking_budget)

        try:
            response = self.client.models.generate_content(
                model=model,
                contents=user,
                config=types.GenerateContentConfig(**cfg_kwargs),
            )
            return response.text
        except Exception as e:
            err_str = str(e)
            # Rate limit: wait and retry once
            if retry and ("quota" in err_str.lower() or "429" in err_str or "resource exhausted" in err_str.lower()):
                time.sleep(30)
                return self._generate(model, system, user, max_tokens, temperature,
                                      call_num, prospect, thinking_budget, retry=False)
            raise APICallError(err_str, call_num=call_num, prospect_name=pname) from e

    def _parse_json(self, raw: str, expected_type: type, call_num: int, prospect: Prospect | None):
        pname = f"{prospect.first_name} @ {prospect.company_name}" if prospect else "compliance"
        text = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise JSONParseError(f"JSON decode error: {e}", call_num=call_num, prospect_name=pname) from e
        if not isinstance(data, expected_type):
            raise JSONParseError(
                f"Expected {expected_type.__name__}, got {type(data).__name__}",
                call_num=call_num,
                prospect_name=pname,
            )
        return data

    @staticmethod
    def _to_email(item: dict) -> Email:
        return Email(
            email_num=int(item.get("email_num", 0)),
            send_day=int(item.get("send_day", 0)),
            send_window=str(item.get("send_window", "")),
            framework=str(item.get("framework", "")),
            subject_line=str(item.get("subject_line", "")),
            body=str(item.get("body", "")),
            cta=str(item.get("cta", "")),
            asset_included=bool(item.get("asset_included", False)),
            asset_type=item.get("asset_type") or None,
            opt_out_included=bool(item.get("opt_out_included", True)),
            validation_notes=str(item.get("validation_notes", "PASS")),
        )


def generate_sequences(
    pipeline: SequencePipeline,
    prospects: list[Prospect],
    on_progress: Callable[[int, int, str], None] | None = None,
) -> tuple[list[Sequence], list[ProspectError]]:
    sequences: list[Sequence] = []
    errors: list[ProspectError] = []

    for i, prospect in enumerate(prospects, 1):
        label = f"{prospect.first_name} @ {prospect.company_name}"
        if on_progress:
            on_progress(i, len(prospects), label)
        try:
            seq = pipeline.generate(prospect)
            sequences.append(seq)
        except PipelineError as e:
            errors.append(ProspectError(prospect=prospect, error=e))

    return sequences, errors

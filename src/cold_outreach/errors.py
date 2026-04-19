class OutreachError(Exception):
    pass


class InputValidationError(OutreachError):
    def __init__(self, issues: list[str]):
        self.issues = issues
        super().__init__("\n".join(issues))


class PipelineError(OutreachError):
    def __init__(self, msg: str, call_num: int, prospect_name: str):
        self.call_num = call_num
        self.prospect_name = prospect_name
        super().__init__(f"[Call {call_num}] {prospect_name}: {msg}")


class APICallError(PipelineError):
    pass


class JSONParseError(PipelineError):
    pass

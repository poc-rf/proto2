"""Workspace domain failures and provider availability."""

class WorkspaceError(ValueError):
    def __init__(self, status: int, code: str, message: str, *, field: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.field = field


def missing_recipe() -> WorkspaceError:
    return WorkspaceError(404, "recipe_not_found", "선택한 데이터셋에 레시피가 없습니다.")



class ProviderError(RuntimeError):
    def __init__(self, status: int | None = None):
        super().__init__("모델 서버 요청에 실패했습니다.")
        self.status = status

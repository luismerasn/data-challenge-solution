"""
Excepciones de dominio de la API de servicios para mapear a Problem Details (RFC 7807).
"""
from __future__ import annotations


class ApiProblemError(Exception):
    """Error base que se traduce en una respuesta HTTP application/problem+json."""

    def __init__(
        self,
        status: int,
        title: str,
        detail: str,
        problem_type: str = "about:blank",
    ) -> None:
        super().__init__(detail)
        self.status = status
        self.title = title
        self.detail = detail
        self.problem_type = problem_type


class InvalidParameterError(ApiProblemError):
    """Parametros de entrada invalidos -> HTTP 400 Bad Request."""

    def __init__(self, detail: str) -> None:
        super().__init__(
            status=400,
            title="Bad Request",
            detail=detail,
            problem_type="https://httpstatuses.com/400",
        )


class StoreNotFoundError(ApiProblemError):
    """Tienda inexistente en el maestro de tiendas -> HTTP 404 Not Found."""

    def __init__(self, store_code: str) -> None:
        super().__init__(
            status=404,
            title="Not Found",
            detail=f"La tienda '{store_code}' no existe.",
            problem_type="https://httpstatuses.com/404",
        )

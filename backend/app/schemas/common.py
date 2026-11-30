from typing import TypeVar

from pydantic import BaseModel
from pydantic import ValidationError as PydanticValidationError

from app.core.errors import ValidationError

ModelT = TypeVar("ModelT", bound=BaseModel)


def validate_input(model: type[ModelT], data: dict) -> ModelT:
    """Validate request data, turning Pydantic errors into a 400 with a readable message."""
    try:
        return model.model_validate(data)
    except PydanticValidationError as error:
        first = error.errors()[0]
        # loc is ("name",) for a field; empty when the whole body is wrong (e.g. a JSON list)
        field = first["loc"][0] if first["loc"] else "body"
        # missing field, or sent empty (request.form.get returns None)
        if first["type"] == "missing" or first["input"] is None:
            message = f"{field} is required"
        else:
            message = f"{field}: {first['msg']}"
        raise ValidationError(message) from None

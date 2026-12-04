from pydantic import BaseModel, Field


class ProcessBatchRequest(BaseModel):
    batch_size: int = Field(default=5, ge=1, le=50)
from pydantic import BaseModel


class ReferralCount(BaseModel):
    count: int

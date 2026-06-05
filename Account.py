from dataclasses import dataclass
from datetime import date


@dataclass
class Account:
    account_id: str
    holder_name: str
    account_type: str
    balance: float
    created_date: date

    def __str__(self) -> str:
        return (
            f"Account(account_id={self.account_id}, holder_name={self.holder_name}, "
            f"account_type={self.account_type}, balance={self.balance}, "
            f"created_date={self.created_date})"
        )

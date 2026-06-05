class AccountNotFoundError(Exception):
    """Raised when an account is not found."""


class InsufficientFundsError(Exception):
    """Raised when a debit operation would make balance negative."""

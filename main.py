from pathlib import Path

from Bank import Bank
from exceptions import AccountNotFoundError, InsufficientFundsError

def run_demo() -> None:
    bank = Bank(
        bank_id="B001",
        bank_name="HTC Bank",
        ifsc_code="HTCB0001",
        location="Hyderabad",
        config_path="config.properties",
    )

    print("\n--- Loading accounts from sample_accounts.xlsx (if present) ---")
    sample_file = Path("sample_accounts.xlsx")
    if sample_file.exists():
        result = bank.load_accounts_to_db(str(sample_file))
        print("Load summary:", result)
    else:
        print("sample_accounts.xlsx not found. Skipping import.")

    print("\n--- All accounts ---")
    bank.display_all_accounts()

    print("\n--- Total balance ---")
    print(bank.get_total_balance())

    print("\n--- Account summary (example: ABC1234567) ---")
    try:
        bank.get_account_summary("ABC1234567")
    except AccountNotFoundError as exc:
        print(exc)

    print("\n--- Update balance demo ---")
    try:
        new_balance = bank.update_balance("ABC1234567", -500090)
        print("Updated balance:", new_balance)
    except (AccountNotFoundError, InsufficientFundsError) as exc:
        print(exc)

    print("\n--- Generate low balance accounts report ---")
    try:
        bank.generate_accounts_report("accounts_report.pdf")
        print("PDF generated: accounts_report.pdf")
    except Exception as exc:
        print("Failed to generate report:", exc)

if __name__ == "__main__":
    run_demo()


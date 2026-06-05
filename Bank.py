import logging
import re
from datetime import date, datetime
from pathlib import Path
from typing import List

from openpyxl import load_workbook
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from Account import Account
from db import get_connection, initialize_tables
from exceptions import AccountNotFoundError, InsufficientFundsError


logging.basicConfig(
    filename="app.log",
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


class Bank:
    def __init__(
        self,
        bank_id: str,
        bank_name: str,
        ifsc_code: str,
        location: str,
        config_path: str = "config.properties",
    ):
        self.bank_id = bank_id
        self.bank_name = bank_name
        self.ifsc_code = ifsc_code
        self.location = location
        self.accounts: List[Account] = []
        self.config_path = config_path

        initialize_tables(self.config_path)
        self._upsert_bank()

    def _upsert_bank(self) -> None:
        conn = get_connection(self.config_path)
        cur = conn.cursor()
        try:
            cur.execute(
                """
                INSERT INTO banks (bank_id, bank_name, ifsc_code, location)
                VALUES (%s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    bank_name = VALUES(bank_name),
                    ifsc_code = VALUES(ifsc_code),
                    location = VALUES(location)
                """,
                (self.bank_id, self.bank_name, self.ifsc_code, self.location),
            )
            conn.commit()
            logger.info("Bank upserted successfully: %s", self.bank_id)
        except Exception as exc:
            logger.exception("Failed to upsert bank: %s", exc)
            raise
        finally:
            cur.close()
            conn.close()

    def add_account(self, account: Account) -> None:
        conn = get_connection(self.config_path)
        cur = conn.cursor()
        try:
            cur.execute(
                """
                INSERT INTO accounts
                (account_id, bank_id, holder_name, account_type, balance, created_date)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    holder_name = VALUES(holder_name),
                    account_type = VALUES(account_type),
                    balance = VALUES(balance),
                    created_date = VALUES(created_date)
                """,
                (
                    account.account_id,
                    self.bank_id,
                    account.holder_name,
                    account.account_type,
                    account.balance,
                    account.created_date,
                ),
            )
            conn.commit()
            logger.info("Account saved: %s", account.account_id)
        except Exception as exc:
            logger.exception("Failed to save account %s: %s", account.account_id, exc)
            raise
        finally:
            cur.close()
            conn.close()

    def display_all_accounts(self) -> None:
        conn = get_connection(self.config_path)
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """
                SELECT account_id, holder_name, account_type, balance, created_date
                FROM accounts
                WHERE bank_id = %s
                ORDER BY account_id
                """,
                (self.bank_id,),
            )
            rows = cur.fetchall()
            if not rows:
                print("No accounts found.")
                return

            for row in rows:
                print(
                    f"ID: {row['account_id']} | Holder: {row['holder_name']} | "
                    f"Type: {row['account_type']} | Balance: {row['balance']} | "
                    f"Created: {row['created_date']}"
                )
        finally:
            cur.close()
            conn.close()

    def get_account_summary(self, account_id: str) -> Account:
        conn = get_connection(self.config_path)
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """
                SELECT account_id, holder_name, account_type, balance, created_date
                FROM accounts
                WHERE bank_id = %s AND account_id = %s
                """,
                (self.bank_id, account_id),
            )
            row = cur.fetchone()
            if not row:
                raise AccountNotFoundError(f"Account not found: {account_id}")

            account = Account(
                account_id=row["account_id"],
                holder_name=row["holder_name"],
                account_type=row["account_type"],
                balance=float(row["balance"]),
                created_date=row["created_date"],
            )
            print(account)
            return account
        finally:
            cur.close()
            conn.close()

    def get_total_balance(self) -> float:
        conn = get_connection(self.config_path)
        cur = conn.cursor()
        try:
            cur.execute(
                "SELECT COALESCE(SUM(balance), 0) FROM accounts WHERE bank_id = %s",
                (self.bank_id,),
            )
            (total_balance,) = cur.fetchone()
            return float(total_balance)
        finally:
            cur.close()
            conn.close()

    def update_balance(self, account_id: str, amount: float) -> float:
        conn = get_connection(self.config_path)
        cur = conn.cursor()
        try:
            cur.execute(
                "SELECT balance FROM accounts WHERE bank_id = %s AND account_id = %s",
                (self.bank_id, account_id),
            )
            row = cur.fetchone()
            if not row:
                raise AccountNotFoundError(f"Account not found: {account_id}")

            current_balance = float(row[0])
            new_balance = current_balance + amount

            if new_balance < 0:
                raise InsufficientFundsError(
                    f"Insufficient funds for account {account_id}. "
                    f"Current: {current_balance}, Requested change: {amount}"
                )

            cur.execute(
                "UPDATE accounts SET balance = %s WHERE bank_id = %s AND account_id = %s",
                (new_balance, self.bank_id, account_id),
            )
            conn.commit()
            logger.info(
                "Balance updated for %s. old=%.2f, delta=%.2f, new=%.2f",
                account_id,
                current_balance,
                amount,
                new_balance,
            )
            return new_balance
        except Exception as exc:
            conn.rollback()
            if isinstance(exc, (AccountNotFoundError, InsufficientFundsError)):
                logger.error("Balance update failed: %s", exc)
                raise
            logger.exception("Unexpected error during balance update: %s", exc)
            raise
        finally:
            cur.close()
            conn.close()

    def generate_accounts_report(self, filepath: str) -> None:
        conn = get_connection(self.config_path)
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute(
                """
                SELECT account_id, holder_name, account_type, balance, created_date
                FROM accounts
                WHERE bank_id = %s AND balance < 1000
                ORDER BY balance ASC
                """,
                (self.bank_id,),
            )
            rows = cur.fetchall()

            c = canvas.Canvas(filepath, pagesize=A4)
            page_width, page_height = A4

            margin_x = 36
            start_y = page_height - 36
            usable_width = page_width - (2 * margin_x)

            col_account = 95
            col_holder = 170
            col_type = 70
            col_balance = 80
            row_height = 20
            table_top_gap = 84

            def draw_header() -> float:
                # Banner
                c.setFillColor(colors.HexColor("#0B3D91"))
                c.rect(margin_x, page_height - 72, usable_width, 36, fill=1, stroke=0)

                c.setFillColor(colors.white)
                c.setFont("Helvetica-Bold", 15)
                c.drawString(margin_x + 10, page_height - 50, "Low Balance Accounts Report")

                c.setFillColor(colors.HexColor("#1F2937"))
                c.setFont("Helvetica", 9)
                c.drawString(margin_x, page_height - 88, f"Bank: {self.bank_name} ({self.bank_id})")
                c.drawString(margin_x, page_height - 102, f"IFSC: {self.ifsc_code} | Location: {self.location}")
                c.drawRightString(
                    page_width - margin_x,
                    page_height - 88,
                    f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
                )

                total_low_balance = sum(float(r["balance"]) for r in rows)
                c.drawRightString(page_width - margin_x, page_height - 102, f"Accounts: {len(rows)}")
                c.drawRightString(
                    page_width - margin_x,
                    page_height - 116,
                    f"Total low balance: {total_low_balance:,.2f}",
                )

                return start_y - table_top_gap

            def draw_table_header(y_pos: float) -> float:
                c.setFillColor(colors.HexColor("#E5E7EB"))
                c.rect(margin_x, y_pos - row_height, usable_width, row_height, fill=1, stroke=0)
                c.setFillColor(colors.HexColor("#111827"))
                c.setFont("Helvetica-Bold", 9)

                x = margin_x + 6
                c.drawString(x, y_pos - 13, "Account ID")
                x += col_account
                c.drawString(x, y_pos - 13, "Holder Name")
                x += col_holder
                c.drawString(x, y_pos - 13, "Type")
                x += col_type
                c.drawRightString(x + col_balance - 6, y_pos - 13, "Balance")
                x += col_balance
                c.drawString(x, y_pos - 13, "Created Date")

                c.setStrokeColor(colors.HexColor("#D1D5DB"))
                c.line(margin_x, y_pos - row_height, margin_x + usable_width, y_pos - row_height)
                return y_pos - row_height

            def draw_footer(page_no: int) -> None:
                c.setFont("Helvetica-Oblique", 8)
                c.setFillColor(colors.HexColor("#6B7280"))
                c.drawString(margin_x, 20, "Confidential - Internal Banking Report")
                c.drawRightString(page_width - margin_x, 20, f"Page {page_no}")

            y = draw_header()
            y = draw_table_header(y)
            page_no = 1

            if not rows:
                c.setFont("Helvetica", 10)
                c.setFillColor(colors.HexColor("#111827"))
                c.drawString(margin_x + 6, y - 16, "No low-balance accounts found.")
            else:
                for idx, row in enumerate(rows, start=1):
                    if y - row_height < 36:
                        draw_footer(page_no)
                        c.showPage()
                        page_no += 1
                        y = draw_header()
                        y = draw_table_header(y)

                    if idx % 2 == 0:
                        c.setFillColor(colors.HexColor("#F9FAFB"))
                        c.rect(margin_x, y - row_height, usable_width, row_height, fill=1, stroke=0)

                    c.setFont("Helvetica", 9)
                    c.setFillColor(colors.HexColor("#111827"))

                    x = margin_x + 6
                    c.drawString(x, y - 13, str(row["account_id"]))
                    x += col_account
                    c.drawString(x, y - 13, str(row["holder_name"])[:30])
                    x += col_holder
                    c.drawString(x, y - 13, str(row["account_type"]).title())
                    x += col_type
                    c.drawRightString(x + col_balance - 6, y - 13, f"{float(row['balance']):,.2f}")
                    x += col_balance
                    c.drawString(x, y - 13, str(row["created_date"]))

                    c.setStrokeColor(colors.HexColor("#E5E7EB"))
                    c.line(margin_x, y - row_height, margin_x + usable_width, y - row_height)
                    y -= row_height

            draw_footer(page_no)

            c.save()
            logger.info("Accounts PDF report generated successfully: %s", filepath)
        except Exception as exc:
            logger.exception("Failed to generate accounts report: %s", exc)
            raise
        finally:
            cur.close()
            conn.close()

    @staticmethod
    def _is_valid_account_id(account_id: str) -> bool:
        return bool(re.fullmatch(r"[A-Z]{3}\d{7}", account_id))

    @staticmethod
    def _is_valid_holder_name(holder_name: str) -> bool:
        return bool(re.fullmatch(r"[A-Za-z ]+", holder_name.strip()))

    @staticmethod
    def _is_valid_account_type(account_type: str) -> bool:
        return account_type.lower() in {"savings", "current"}

    @staticmethod
    def _parse_created_date(value) -> date | None:
        if isinstance(value, datetime):
            parsed = value.date()
        elif isinstance(value, date):
            parsed = value
        elif isinstance(value, str):
            try:
                parsed = datetime.strptime(value.strip(), "%Y-%m-%d").date()
            except ValueError:
                return None
        else:
            return None

        if parsed > date.today():
            return None
        return parsed

    def load_accounts_to_db(self, filepath: str) -> dict:
        summary = {"loaded": 0, "skipped": 0, "errors": []}
        file_path_obj = Path(filepath)

        if not file_path_obj.exists():
            msg = f"Input xlsx file not found: {filepath}"
            logger.error(msg)
            raise FileNotFoundError(msg)

        try:
            workbook = load_workbook(filepath)
            sheet = workbook.active

            for idx, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
                try:
                    account_id, holder_name, account_type, balance, created_date = row

                    if not isinstance(account_id, str) or not self._is_valid_account_id(account_id):
                        raise ValueError("Invalid account_id format")

                    if not isinstance(holder_name, str) or not self._is_valid_holder_name(holder_name):
                        raise ValueError("Invalid holder_name")

                    if not isinstance(account_type, str) or not self._is_valid_account_type(account_type):
                        raise ValueError("Invalid account_type")

                    balance_value = float(balance)
                    if balance_value < 0:
                        raise ValueError("Balance must be positive")

                    parsed_date = self._parse_created_date(created_date)
                    if not parsed_date:
                        raise ValueError("Invalid created_date (future or format issue)")

                    account = Account(
                        account_id=account_id,
                        holder_name=holder_name.strip(),
                        account_type=account_type.lower().strip(),
                        balance=balance_value,
                        created_date=parsed_date,
                    )
                    self.add_account(account)
                    summary["loaded"] += 1
                except Exception as row_exc:
                    summary["skipped"] += 1
                    err = f"Row {idx}: {row_exc}"
                    summary["errors"].append(err)
                    logger.warning("Skipped invalid row %s: %s", idx, row_exc)

            logger.info(
                "Accounts load completed. loaded=%s skipped=%s",
                summary["loaded"],
                summary["skipped"],
            )
            return summary
        except Exception as exc:
            logger.exception("Failed to load accounts from xlsx: %s", exc)
            raise

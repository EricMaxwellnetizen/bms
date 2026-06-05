import configparser
from pathlib import Path
import mysql.connector

DEFAULT_CONFIG_PATH = "config.properties"


def load_db_config(config_path: str = DEFAULT_CONFIG_PATH) -> dict:
    parser = configparser.ConfigParser()
    parser.read(config_path)
    if "mysql" not in parser:
        raise ValueError("Missing [mysql] section in config.properties")

    section = parser["mysql"]
    return {
        "host": section.get("host"),
        "port": section.getint("port"),
        "user": section.get("user"),
        "password": section.get("password"),
        "database": section.get("database"),
    }


def get_connection(config_path: str = DEFAULT_CONFIG_PATH):
    config_file = Path(config_path)
    if not config_file.exists():
        raise FileNotFoundError(f"DB config file not found: {config_path}")

    db_config = load_db_config(config_path)
    return mysql.connector.connect(**db_config)


def _table_has_required_account_columns(cur) -> bool:
    cur.execute("SHOW COLUMNS FROM accounts")
    columns = {row[0] for row in cur.fetchall()}
    required = {"account_id", "bank_id", "holder_name", "account_type", "balance", "created_date"}
    return required.issubset(columns)


def initialize_tables(config_path: str = DEFAULT_CONFIG_PATH, reset_if_mismatch: bool = True) -> None:
    conn = get_connection(config_path)
    cur = conn.cursor()
    try:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS banks (
                bank_id VARCHAR(20) PRIMARY KEY,
                bank_name VARCHAR(100) NOT NULL,
                ifsc_code VARCHAR(20) NOT NULL,
                location VARCHAR(100) NOT NULL
            )
            """
        )

        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS accounts (
                account_id VARCHAR(10) PRIMARY KEY,
                bank_id VARCHAR(20) NOT NULL,
                holder_name VARCHAR(100) NOT NULL,
                account_type VARCHAR(20) NOT NULL,
                balance DECIMAL(15,2) NOT NULL,
                created_date DATE NOT NULL,
                CONSTRAINT fk_bank_accounts
                    FOREIGN KEY (bank_id)
                    REFERENCES banks(bank_id)
                    ON DELETE CASCADE
                    ON UPDATE CASCADE,
                CONSTRAINT chk_account_type
                    CHECK (account_type IN ('savings', 'current')),
                CONSTRAINT chk_balance_non_negative
                    CHECK (balance >= 0)
            )
            """
        )

        if reset_if_mismatch:
            try:
                if not _table_has_required_account_columns(cur):
                    cur.execute("DROP TABLE IF EXISTS accounts")
                    cur.execute(
                        """
                        CREATE TABLE accounts (
                            account_id VARCHAR(10) PRIMARY KEY,
                            bank_id VARCHAR(20) NOT NULL,
                            holder_name VARCHAR(100) NOT NULL,
                            account_type VARCHAR(20) NOT NULL,
                            balance DECIMAL(15,2) NOT NULL,
                            created_date DATE NOT NULL,
                            CONSTRAINT fk_bank_accounts
                                FOREIGN KEY (bank_id)
                                REFERENCES banks(bank_id)
                                ON DELETE CASCADE
                                ON UPDATE CASCADE,
                            CONSTRAINT chk_account_type
                                CHECK (account_type IN ('savings', 'current')),
                            CONSTRAINT chk_balance_non_negative
                                CHECK (balance >= 0)
                        )
                        """
                    )
            except mysql.connector.Error:
                pass

        conn.commit()
    finally:
        cur.close()
        conn.close()

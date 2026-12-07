"""Pruebas propias del estudiante (TODO EXAMEN 5).

Cada prueba revisa una condición que las pruebas visibles no cubren:

1. Financiera: un período de un solo día con un movimiento creado en fromDate,
   un movimiento posterior a toDate que no participa y un cierre en números rojos.
2. Seguridad: una mutación hacia la cuenta de otra empresa se rechaza sin crear
   filas ni alterar el saldo de esa empresa.
3. Idempotencia: el importe se compara normalizado como Decimal, otra llave crea
   otro movimiento y la llave es independiente por empresa.
"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.store import store

from .conftest import graphql


SERIES = """
query Series($accountId: ID!, $fromDate: Date!, $toDate: Date!) {
  accountFinancialSeries(accountId: $accountId, fromDate: $fromDate, toDate: $toDate) {
    openingBalance
    closingBalance
    points { date totalIncome totalExpense net balance }
  }
}
"""

CREATE = """
mutation Create($input: CreateTransactionInput!) {
  createTransaction(input: $input) { id amount }
}
"""


def create(
    client: TestClient,
    token: str,
    *,
    account_id: str = "account-a-bank",
    transaction_date: str = "2026-11-07",
    transaction_type: str = "INCOME",
    amount: str = "10.00",
    key: str,
) -> dict:
    return graphql(
        client,
        token,
        CREATE,
        {
            "input": {
                "accountId": account_id,
                "transactionDate": transaction_date,
                "transactionType": transaction_type,
                "amount": amount,
                "idempotencyKey": key,
            }
        },
    )


def series(client: TestClient, token: str, account_id: str, from_date: str, to_date: str) -> dict:
    payload = graphql(
        client,
        token,
        SERIES,
        {"accountId": account_id, "fromDate": from_date, "toDate": to_date},
    )
    assert "errors" not in payload
    return payload["data"]["accountFinancialSeries"]


def test_single_day_period_counts_movement_on_from_date_and_ignores_later_ones(
    client: TestClient,
) -> None:
    # Egreso el mismo día del período que lleva la cuenta a números rojos, y un
    # ingreso al día siguiente que queda fuera del período.
    assert "errors" not in create(
        client,
        "admin-empresa-a",
        transaction_date="2026-11-05",
        transaction_type="EXPENSE",
        amount="1500.00",
        key="student-red-day",
    )
    assert "errors" not in create(
        client,
        "admin-empresa-a",
        transaction_date="2026-11-06",
        transaction_type="INCOME",
        amount="999.00",
        key="student-after-period",
    )

    result = series(client, "admin-empresa-a", "account-a-bank", "2026-11-05", "2026-11-05")

    # Saldo inicial: 1000 base + 200 + 300 - 100 + 50 (activos anteriores al día 5).
    assert result["openingBalance"] == "1450.00"
    assert result["points"] == [
        {
            "date": "2026-11-05",
            "totalIncome": "0.00",
            "totalExpense": "1500.00",
            "net": "-1500.00",
            "balance": "-50.00",
        }
    ]
    assert result["closingBalance"] == "-50.00"


def test_company_a_cannot_create_movements_in_company_b_account(
    client: TestClient,
) -> None:
    rows_before = len(store.transactions)

    payload = create(
        client,
        "admin-empresa-a",
        account_id="account-b-private",
        transaction_type="EXPENSE",
        amount="5000.00",
        key="student-cross-company",
    )

    raw = json.dumps(payload, ensure_ascii=False)
    assert payload["data"] is None
    assert payload["errors"][0]["message"] == "Cuenta no disponible"
    for secret in ("Cuenta privada", "company-b", "5000.00", "7500.00"):
        assert secret not in raw
    assert len(store.transactions) == rows_before

    # El saldo de la Empresa B no cambió.
    own = series(client, "admin-empresa-b", "account-b-private", "2026-11-01", "2026-11-07")
    assert own["closingBalance"] == "7500.00"


def test_idempotency_normalizes_amount_and_scopes_keys_per_company(
    client: TestClient,
) -> None:
    first = create(client, "admin-empresa-a", amount="25.00", key="student-key")
    # Mismo importe escrito de otra forma: es la misma operación.
    retry = create(client, "admin-empresa-a", amount="25", key="student-key")
    # Mismos datos con otra llave: es un movimiento legítimo distinto.
    other_key = create(client, "admin-empresa-a", amount="25.00", key="student-key-2")
    # La Empresa B puede usar la misma llave en su propia cuenta.
    company_b = create(
        client,
        "admin-empresa-b",
        account_id="account-b-private",
        amount="25.00",
        key="student-key",
    )

    for payload in (first, retry, other_key, company_b):
        assert "errors" not in payload

    first_id = first["data"]["createTransaction"]["id"]
    assert retry["data"]["createTransaction"]["id"] == first_id
    assert other_key["data"]["createTransaction"]["id"] != first_id
    assert company_b["data"]["createTransaction"]["id"] != first_id

    rows = [item for item in store.transactions if item.idempotency_key == "student-key"]
    assert sorted(item.account_id for item in rows) == ["account-a-bank", "account-b-private"]

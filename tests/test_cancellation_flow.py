from datetime import datetime, timedelta

import pytest

import main
import orders
import storage


NOW = datetime(2026, 5, 1, 12, 0, 0)


@pytest.fixture
def records(tmp_path, monkeypatch):
    # Wszystkie zapisy trafiają do tymczasowego katalogu, także w razie błędu testu.
    monkeypatch.setattr(storage, "DATA_DIRECTORY", tmp_path)
    monkeypatch.setattr(main, "get_current_datetime", lambda: NOW)
    order = {
        "id": "ORD-0001",
        "customer_id": "CUS-001",
        "created_at": NOW.isoformat(),
        "status": "PAID",
        "payment_method": "CARD",
        "delivery_method": "COURIER",
        "items": [{"product_id": "PRD-001", "quantity": 2, "unit_price": 12.50}],
        "total": 25.0,
    }
    data = [order, {**order, "id": "ORD-0002", "status": "DELIVERED"}]
    orders.save_orders(data)
    return data


def run_menu(monkeypatch, capsys, *answers):
    inputs = iter(("6", *answers, "0"))
    monkeypatch.setattr("builtins.input", lambda prompt: next(inputs))
    main.main()
    assert next(inputs, None) is None
    return capsys.readouterr().out


@pytest.mark.parametrize("status", ["NEW", "PAID", "PROCESSING"])
@pytest.mark.parametrize("method", orders.PAYMENT_METHODS)
def test_success_changes_only_status(records, monkeypatch, capsys, status, method):
    records[0].update(status=status, payment_method=method)
    orders.save_orders(records)
    out = run_menu(monkeypatch, capsys, " ord-0001 ", " TaK ")
    saved = orders.load_orders()
    assert saved == [{**records[0], "status": "CANCELLED"}, records[1]]
    assert "Anulowano zamówienie ORD-0001" in out
    if method == "CASH_ON_DELIVERY":
        assert "zwrot" not in out
    else:
        assert out.count("ręczny zwrot") == 1
        if status == "PAID":
            assert "Wymagany jest ręczny zwrot środków." in out
            assert "Sprawdź płatność" not in out
        else:
            assert "Jeśli środki wpłynęły" in out
            assert "Jeśli nie wpłynęły, nie zlecaj zwrotu." in out

    report = orders.build_order_report(saved)
    assert report["status_counts"]["CANCELLED"] == 1
    assert report["status_values"]["CANCELLED"] == 25.0
    assert report["total_value"] == 50.0
    assert report["order_count"] == 2


@pytest.mark.parametrize(
    "answers, message",
    [
        ([""], "format ORD-0001"),
        (["abc"], "format ORD-0001"),
        (["ORD-9999"], "Nie znaleziono"),
        (["ORD-0002"], "dostarczono"),
        (["ORD-0001", ""], "Nie potwierdzono"),
        (["ORD-0001", "nie"], "Nie potwierdzono"),
        (["ORD-0001", "może"], "Nie potwierdzono"),
    ],
)
def test_no_write_without_approval(records, monkeypatch, capsys, answers, message):
    monkeypatch.setattr(orders, "save_orders", lambda data: pytest.fail("Nieoczekiwany zapis"))
    out = run_menu(monkeypatch, capsys, *answers)
    assert message in out
    assert "zwrot środków" not in out
    assert orders.load_orders() == records


def test_repeated_cancellation_does_not_repeat_refund(records, monkeypatch, capsys):
    run_menu(monkeypatch, capsys, "ORD-0001", "tak")
    before = orders.load_orders()
    out = run_menu(monkeypatch, capsys, "ORD-0001")
    assert "już anulowane" in out
    assert "zwrot" not in out
    assert orders.load_orders() == before


def test_limit_expires_while_waiting_for_confirmation(records, monkeypatch, capsys):
    times = iter([NOW + timedelta(minutes=29), NOW + timedelta(minutes=30, seconds=1)])
    monkeypatch.setattr(main, "get_current_datetime", lambda: next(times))
    out = run_menu(monkeypatch, capsys, "ORD-0001", "tak")
    assert "Upłynął czas" in out
    assert "zwrot" not in out
    assert orders.load_orders() == records


def test_changed_order_is_not_overwritten(records):
    preview = records[0].copy()
    records[0]["status"] = "SHIPPED"
    orders.save_orders(records)
    with pytest.raises(ValueError, match="zmieniły"):
        orders.cancel_order(preview, NOW)
    assert orders.load_orders() == records


def test_save_failure_keeps_original_and_suppresses_success(records, monkeypatch, capsys):
    # Katalog zamiast pliku tymczasowego wymusza błąd zapisu nawet dla administratora.
    storage.get_data_path("orders.json.tmp").mkdir()
    before = storage.get_data_path("orders.json").read_bytes()
    out = run_menu(monkeypatch, capsys, "ORD-0001", "tak")
    assert "Nie można zapisać" in out
    assert "Anulowano zamówienie" not in out
    assert "zwrot" not in out
    assert storage.get_data_path("orders.json").read_bytes() == before
    assert orders.load_orders() == records


def test_standard_status_change_keeps_its_rules():
    order = {"status": "DELIVERED"}
    orders.change_order_status(order, "NEW")
    assert order["status"] == "NEW"
    with pytest.raises(ValueError):
        orders.change_order_status(order, "CANCELLED")
    assert order["status"] == "NEW"
    cancelled = {"status": "CANCELLED"}
    with pytest.raises(ValueError):
        orders.change_order_status(cancelled, "NEW")
    assert cancelled["status"] == "CANCELLED"

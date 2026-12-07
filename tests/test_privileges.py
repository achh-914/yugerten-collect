from sqlalchemy import text


def has(conn, table, priv):
    return conn.execute(
        text("SELECT has_table_privilege('app_user', :t, :p)"), {"t": table, "p": priv}
    ).scalar_one()


def test_privilege_defaults_are_restrictive(admin_engine):
    with admin_engine.begin() as conn:
        conn.execute(text("CREATE TABLE _probe (x int)"))
        assert has(conn, "_probe", "SELECT") and has(conn, "_probe", "INSERT")
        assert not has(conn, "_probe", "UPDATE")
        assert not has(conn, "_probe", "DELETE")
        conn.execute(text("DROP TABLE _probe"))
        for tb in ("agent_actions", "invoice_holds"):
            assert not has(conn, tb, "UPDATE") and not has(conn, tb, "DELETE")
        assert has(conn, "invoices", "UPDATE") and has(conn, "promises", "UPDATE")

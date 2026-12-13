"""Exercise only a unique disposable Windows credential, never a configured account."""
import sys
from uuid import uuid4


def main():
    if sys.platform != "win32":
        raise SystemExit("Run on a Windows desktop runner")
    from booktr.credentials import native_vault
    name = "BookTr release check " + uuid4().hex
    address = (name, "temporary-check")
    vault = native_vault()
    assert vault.get_password(*address) is None
    try:
        vault.set_password(*address, "temporary-test-value")
        assert native_vault().get_password(*address) == "temporary-test-value"
        vault.set_password(*address, "replacement-test-value")
        assert native_vault().get_password(*address) == "replacement-test-value"
    finally:
        if vault.get_password(*address) is not None:
            vault.delete_password(*address)
    assert native_vault().get_password(*address) is None
    print("Windows credential save, reopen, replacement and deletion verified")


if __name__ == "__main__":
    main()

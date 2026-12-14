"""
Benutzerverwaltung fuer das Strato-Portal (nur fuer den Admin auf dem Server).

Aufruf (auf dem Server im Ordner strato-portal):
  docker compose exec portal-auth python manage.py add <name>        Benutzer anlegen (Passwort wird abgefragt)
  docker compose exec portal-auth python manage.py add <name> --gen  Benutzer mit Zufallspasswort anlegen
  docker compose exec portal-auth python manage.py passwd <name>     Passwort zuruecksetzen (meldet ueberall ab)
  docker compose exec portal-auth python manage.py logout <name>     Auf allen Geraeten abmelden
  docker compose exec portal-auth python manage.py delete <name>     Benutzer loeschen
  docker compose exec portal-auth python manage.py list              Alle Benutzer anzeigen
"""
import argparse
import getpass
import secrets
import string
import sys

import store


def _ask_password() -> str:
    while True:
        pw = getpass.getpass("Passwort: ")
        err = store.validate_password(pw)
        if err:
            print(err)
            continue
        if getpass.getpass("Passwort wiederholen: ") != pw:
            print("Passwoerter stimmen nicht ueberein.")
            continue
        return pw


def _gen_password() -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(14))


def _get_password(generate: bool) -> str:
    if generate:
        pw = _gen_password()
        print(f"Generiertes Passwort: {pw}")
        return pw
    return _ask_password()


def main() -> int:
    parser = argparse.ArgumentParser(description="Strato-Portal Benutzerverwaltung")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for cmd in ("add", "passwd"):
        p = sub.add_parser(cmd)
        p.add_argument("name")
        p.add_argument("--gen", action="store_true", help="Zufallspasswort erzeugen statt abfragen")
    for cmd in ("delete", "logout"):
        sub.add_parser(cmd).add_argument("name")
    sub.add_parser("list")
    args = parser.parse_args()

    if args.cmd == "list":
        users = store.load_users()
        if not users:
            print("Keine Benutzer angelegt.")
        for name, u in sorted(users.items()):
            print(f"{name:<32} angelegt: {u.get('created', '?')}")
        return 0

    name = store.normalize_username(args.name)
    err = store.validate_username(name)
    if err:
        print(err)
        return 1

    try:
        if args.cmd == "add":
            if name in store.load_users():
                print(f"Benutzer '{name}' existiert bereits. Zum Zuruecksetzen: passwd {name}")
                return 1
            store.set_password(name, _get_password(args.gen), create=True)
            print(f"Benutzer '{name}' angelegt.")
        elif args.cmd == "passwd":
            store.set_password(name, _get_password(args.gen))
            print(f"Passwort fuer '{name}' geaendert. Alle Sitzungen wurden beendet.")
        elif args.cmd == "logout":
            store.bump_version(name)
            print(f"'{name}' wurde auf allen Geraeten abgemeldet.")
        elif args.cmd == "delete":
            store.delete_user(name)
            print(f"Benutzer '{name}' geloescht.")
    except KeyError:
        print(f"Benutzer '{name}' existiert nicht.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

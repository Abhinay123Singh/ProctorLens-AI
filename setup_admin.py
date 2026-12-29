"""Local console only. Never pass a password as a command argument."""
from pathlib import Path
import sys
from getpass import getpass
from services.portal import AlreadyInitialized, migrate, setup

if __name__=="__main__":
    root = Path(__file__).resolve().parent
    if sys.argv[1:]==["--migrate"]:
        migrate(root)
        print("Local schema ready.")
    elif sys.stdin.isatty() and len(sys.argv)==1:
        org = input("Institution: ")
        email = input("Administrator email: ")
        password = getpass("Password (12–256 characters): ")
        if password!=getpass("Repeat password: "):
            sys.exit("Passwords do not match.")
        try:
            setup(root,org,email,password)
        except AlreadyInitialized:
            print("Administrator setup already completed.")
            sys.exit(0)
        except ValueError as exc:
            sys.exit(str(exc))
        print("Administrator created.")
    else:
        sys.exit("Run from an interactive terminal.")


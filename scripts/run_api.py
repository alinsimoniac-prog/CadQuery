"""
Arranca la API buscando un puerto libre en vez de asumir uno fijo -- el default de
uvicorn (8000) puede estar ocupado por otra cosa en local.

Uso: python scripts/run_api.py [--host HOST] [--no-reload]
"""

import argparse
import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import uvicorn


def find_free_port(host: str) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return s.getsockname()[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--no-reload", action="store_true")
    args = parser.parse_args()

    port = find_free_port(args.host)
    print(f"Puerto libre encontrado: {port}")
    print(f"API disponible en: http://{args.host}:{port}  (docs en http://{args.host}:{port}/docs)")

    uvicorn.run("bearing_gen.api.main:app", host=args.host, port=port, reload=not args.no_reload)


if __name__ == "__main__":
    main()

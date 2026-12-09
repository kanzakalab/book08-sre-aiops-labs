# SRE & AIOps for AI Systems: Labs

Companion code for **SRE & AIOps for AI Systems** by Md Saif Zaman and Md Arif Hossen,
Book 8 of *The Enterprise AI Engineering Series*.
The book: <https://leanpub.com/sre-and-aiops-for-ai-systems>

*Good, Fast, and Affordable. Measured Every Minute.* Every chapter of the book ends with a lab, and every lab is here with its tests.
Every lab runs offline on an ordinary laptop and ships with automated tests. Traffic, failures, and telemetry come from a seeded simulator, so every figure can be checked; optional steps use a local Kubernetes cluster with Prometheus and Grafana.

## Quick start

You need Python 3.9 or later and Git. The core labs use only the standard library, run offline, and need no GPU
and no paid API.

```bash
git clone https://github.com/kanzakalab/book08-sre-aiops-labs
cd book08-sre-aiops-labs
make check        # runs every lab's tests, offline
```

Without `make`: `python3 -m unittest discover -s labs -p "test_*.py" -v`

On Windows, type `python` (or `py`) where this page shows `python3`.

## Layout

| Folder | What it holds |
|---|---|
| `labs/ch00` … `labs/ch18` | One folder per chapter: the code and its tests |
| `labs/shared` | The fictional company's shared code and data that the labs build on |
| `labs/solutions` | Worked solutions to the exercises |
| `labs/real` | Optional runs with real tools; their measured results are saved as `measured_*.json` |

## Optional: real tools

Each optional lab says what it needs, and every test passes without it. See `VERSIONS.md` for the versions the labs
were last tested with.

## Safety

The labs run offline against small simulated systems in this repository. Before you use any of this
code on real systems, read the book's chapters on safety, and let a person approve every destructive action.

## Errata and feedback

Corrections are listed in `VERSIONS.md`. For reviews, feedback, and questions about the book or the
series: review@kanzaka.com

## License

- MIT, see `LICENSE`.

Ledgerline and all people, companies, documents, and numbers in this repository are fictional.

# One-word commands: make install | run | test | app | serve
# Windows without make: .\make.cmd <target> (same targets)
ifeq ($(OS),Windows_NT)
PYTHON ?= python
PY := .venv/Scripts/python.exe
else
PYTHON ?= python3
PY := .venv/bin/python
endif

.PHONY: install run test app serve

install:
	$(PYTHON) -m venv .venv
	$(PY) -m pip install -r requirements.txt
	-$(PY) -m pre_commit install

run:
	$(PY) -m agent.pipeline sample_data/leads.csv

test:
	$(PY) -m pytest --cov=agent --cov-report=term-missing --cov-fail-under=80

app:
	$(PY) -m streamlit run app.py

serve:
	$(PY) -m http.server 8765 --bind 127.0.0.1 --directory sample_sites

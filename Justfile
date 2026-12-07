default: lint

# Lint and check formatting of all Python scripts
lint:
    ruff check .
    ruff format --check .

# Auto-fix lint issues and format all Python scripts
fmt:
    ruff check --fix .
    ruff format .

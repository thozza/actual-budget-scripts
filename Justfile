default: lint

# Lint and check formatting of all Python scripts
lint:
    ruff check .
    ruff format --check .

# Auto-fix lint issues and format all Python scripts
fmt:
    ruff check --fix .
    ruff format .

# Install Node.js dependencies of ynab4-deferred-income. Install scripts are
# not needed: better-sqlite3 ships prebuilt binaries for common platforms.
setup:
    npm --prefix ynab4-deferred-income ci --ignore-scripts

# Update package-lock.json of ynab4-deferred-income to the newest versions
# that package.json allows (run just setup afterwards)
update-locks:
    npm --prefix ynab4-deferred-income update --package-lock-only --ignore-scripts

# Run all tests
test: test-py test-js

# Run the Python tests
test-py:
    pytest

# Run the Node.js tests of ynab4-deferred-income
test-js:
    npm --prefix ynab4-deferred-income test

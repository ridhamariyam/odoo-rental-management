# Rental Management for Odoo 18 Community

An Odoo module for shops that rent out items, such as bridal wear.

**Status:** in development. The module installs, but has no features yet.

## Requirements

Docker with Docker Compose.

## Start

```bash
cp .env.example .env        # first time only, then set your own password

# First time only: create the "rental" database and install the module
docker compose run --rm odoo odoo -d rental -i rental_management --stop-after-init

docker compose up -d
```

Open <http://localhost:8069/odoo?db=rental> and log in with `admin` / `admin`.
These are Odoo's defaults for a new local database. Never use them on a real server.

## Upgrade after changing the code

```bash
docker compose run --rm odoo odoo -d rental -u rental_management --stop-after-init
docker compose restart odoo
```

`-u` reloads XML and CSV files and updates the database tables. The restart
makes the running server load the new Python code.

## Test

Tests run in their own database, so they never touch your working data:

```bash
docker compose run --rm odoo odoo -d rental_test -i rental_management \
  --test-tags /rental_management --stop-after-init
```

The first run creates the database. After that, replace `-i` with `-u`, which
upgrades the module and runs its tests again in a few seconds.

For a completely clean run, drop the test database and use `-i` again:

```bash
docker compose exec db dropdb -U odoo --if-exists rental_test
```

## Stop

```bash
docker compose down         # keeps your data
```

`docker compose down -v` also **deletes** the database and uploaded files.

## License

[LGPL-3](LICENSE)

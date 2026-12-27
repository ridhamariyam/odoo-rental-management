# Rental Management for Odoo 18 Community

An Odoo module for shops that rent out items, such as bridal wear. Every piece
is unique, needs cleaning between customers and must never be promised twice.

## Features

- Bookings with items, totals, deposit tracking and a clear workflow:
  draft → confirmed → picked up → returned, or cancelled
- Double bookings blocked on the server, including cleaning days
- "Find Available Items" by date, branch, category and size
- Staff limited to their assigned branches; managers see everything
- Customer invoice created from a booking
- PDF rental agreement
- Daily check that flags overdue returns and reminds the responsible person
- Revenue report by branch and item (pivot and graph)

## Screenshots

**Bookings.** Overdue returns are shown in red.

![List of bookings with coloured statuses](docs/01-bookings-list.png)

**Double bookings are refused,** including cleaning days.

![Error message saying the gown is already booked](docs/07-double-booking.png)

**Find Available Items** by date, category and size.

![Dialog listing free wedding gowns in size 38](docs/06-find-items.png)

**Revenue report** by branch and item.

![Pivot table of revenue by branch, item and month](docs/10-revenue-pivot.png)

<details>
<summary>More screenshots</summary>

| | |
|---|---|
| Overdue booking with reminder<br>![Booking form with overdue ribbon and planned activity](docs/02-booking-form.png) | Calendar by branch<br>![Month calendar of bookings](docs/03-calendar.png) |
| Bookings by status<br>![Kanban board with a column per status](docs/04-kanban.png) | Items<br>![Item cards with images, sizes and rates](docs/05-items.png) |
| Rental agreement (PDF)<br>![Printed rental agreement with signature lines](docs/08-agreement.png) | Customer invoice<br>![Draft invoice created from a booking](docs/09-invoice.png) |
| Revenue graph<br>![Stacked bars of revenue by branch](docs/11-revenue-graph.png) | Staff view: own branch only<br>![Bookings of one branch as seen by staff](docs/12-staff-view.png) |

</details>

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

The database includes fictional demo data. To see what a staff member of one
branch sees, log in with `staff` / `staff`. This user only exists in demo data.
Add `--without-demo=all` to the install command for an empty database.

## Upgrade after changing the code

```bash
docker compose stop odoo
docker compose run --rm odoo odoo -d rental -u rental_management --stop-after-init
docker compose up -d
```

`-u` reloads XML and CSV files and updates the database tables. Stopping the
server first keeps the old code from running against the new tables.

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
docker compose exec db dropdb -U odoo --if-exists --force rental_test
```

## Stop

```bash
docker compose down         # keeps your data
```

`docker compose down -v` also **deletes** the database and uploaded files.

## How it works

| Folder | Contents |
|---|---|
| `models/` | Tables and business rules |
| `wizard/` | "Find Available Items" |
| `security/` | User groups, access rights (CSV) and record rules (XML) |
| `views/`, `report/` | Screens, menus, PDF agreement and revenue report |
| `data/`, `demo/` | Sequence, scheduled action and fictional demo data |
| `tests/` | Automated tests |

**When is an item busy?** From the start date to the end date, plus its cleaning
days. An item that is late stays busy until it is returned. Once returned, only
its cleaning days still count.

**Two people confirm the same item at once.** Odoo uses PostgreSQL's
`REPEATABLE READ` isolation, so after waiting for a lock a transaction still sees
old data. The module therefore locks the item rows *and* updates them. PostgreSQL
then rejects the second transaction, Odoo retries it with fresh data, and the
retry finds the conflict. `tests/test_concurrency.py` checks this with separate
database transactions.

**Branch access.** Record rules filter what staff can read and change. The
availability check deliberately bypasses them with `sudo()`, so a conflict is
found even when the user may not see the other booking.

**Invoices.** Staff can create the draft invoice of their own booking without
having general accounting rights. The deposit is not invoiced, because it is
money to give back. An invoiced booking is locked until its invoice is cancelled
or credited.

## Limitations

- Booking totals exclude taxes. Invoice lines have no product, so they use the
  default taxes of the income account.
- Deposits are tracked on the booking but not posted in accounting.
- Late fees are not calculated.
- Raising an item's cleaning days does not recheck bookings already confirmed.

## License

[LGPL-3](LICENSE)

{
    "name": "Rental Management",
    "version": "18.0.1.0.0",
    "summary": "Bookings and availability for shops that rent out items",
    "category": "Sales",
    "author": "Ridha",
    "license": "LGPL-3",
    "depends": ["mail"],
    "data": [
        "security/ir.model.access.csv",
        "data/ir_sequence_data.xml",
        "wizard/rental_availability_wizard_views.xml",
    ],
    "application": True,
    "installable": True,
}

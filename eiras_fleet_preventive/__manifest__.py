# Copyright 2026 - TODAY, Escodoo
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

{
    "name": "Eiras Fleet Preventive Maintenance",
    "summary": "Monitor preventive maintenance by odometer or hour meter",
    "version": "16.0.1.0.0",
    "category": "Human Resources/Fleet",
    "license": "AGPL-3",
    "author": "Escodoo",
    "website": "https://github.com/Escodoo/eiras-addons",
    "depends": ["fleet", "maintenance"],
    "data": [
        "security/ir.model.access.csv",
        "security/fleet_preventive_security.xml",
        "data/fleet_preventive_data.xml",
        "views/fleet_preventive_views.xml",
    ],
    "installable": True,
}

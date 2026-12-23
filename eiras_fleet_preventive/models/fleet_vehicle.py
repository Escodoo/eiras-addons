# Copyright 2026 - TODAY, Escodoo
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import fields, models


class FleetVehicle(models.Model):
    _inherit = "fleet.vehicle"

    preventive_odometer_ids = fields.One2many("fleet.vehicle.odometer", "vehicle_id")


class FleetVehicleModelCategory(models.Model):
    _inherit = "fleet.vehicle.model.category"

    preventive_plan_id = fields.Many2one(
        "fleet.preventive.plan",
        string="Preventive Maintenance Plan",
        domain=[("cycle_ids", "!=", False)],
        ondelete="restrict",
    )

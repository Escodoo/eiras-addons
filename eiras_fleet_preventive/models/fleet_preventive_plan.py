# Copyright 2026 - TODAY, Escodoo
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from math import floor

from odoo import fields, models
from odoo.tools.float_utils import float_is_zero

PREVENTIVE_UNITS = [
    ("kilometers", "km"),
    ("hours", "h"),
]


class FleetPreventivePlan(models.Model):
    _name = "fleet.preventive.plan"
    _description = "Fleet preventive maintenance plan"
    _order = "name, id"

    name = fields.Char(required=True, translate=True)
    unit = fields.Selection(PREVENTIVE_UNITS, required=True, default="kilometers")
    warning_margin = fields.Float(
        required=True,
        help="Notify the fleet team when the remaining usage is within this margin.",
    )
    tolerance_margin = fields.Float(
        required=True,
        help="Usage allowed beyond the target before maintenance is marked overdue.",
    )

    cycle_ids = fields.One2many(
        "fleet.preventive.plan.cycle", "plan_id", string="Maintenance Cycles"
    )

    _sql_constraints = [
        (
            "nonnegative_margins",
            "CHECK(warning_margin >= 0 AND tolerance_margin >= 0)",
            "The warning and tolerance margins must be greater than or equal to zero.",
        ),
    ]

    def _next_milestone(self, reading):
        self.ensure_one()
        return min(
            (floor(reading / cycle.interval) + 1) * cycle.interval
            for cycle in self.cycle_ids
        )

    def _cycles_matching_milestone(self, reading):
        self.ensure_one()
        return self.cycle_ids.filtered(
            lambda cycle: float_is_zero(reading % cycle.interval, precision_digits=6)
        )

    def _cycles_at_milestone(self, reading):
        self.ensure_one()
        if not reading:
            return self.env["fleet.preventive.plan.cycle"]
        # A milestone between cycles still gets the basic (shortest) service.
        return (
            self._cycles_matching_milestone(reading)
            or self.cycle_ids.sorted("interval")[:1]
        )


class FleetPreventivePlanCycle(models.Model):
    _name = "fleet.preventive.plan.cycle"
    _description = "Fleet preventive maintenance cycle"
    _order = "interval, id"

    name = fields.Char(required=True, translate=True)
    plan_id = fields.Many2one(
        "fleet.preventive.plan", required=True, ondelete="cascade", index=True
    )
    interval = fields.Integer(required=True)
    checklist = fields.Text(help="Enter one service per line.")

    _sql_constraints = [
        (
            "positive_interval",
            "CHECK(interval > 0)",
            "The interval must be greater than zero.",
        ),
        (
            "unique_plan_interval",
            "UNIQUE(plan_id, interval)",
            "Each interval can appear only once in a preventive maintenance plan.",
        ),
    ]

# Copyright 2026 - TODAY, Escodoo
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from math import floor

from odoo import fields, models
from odoo.tools.float_utils import float_round

PREVENTIVE_UNITS = [
    ("kilometers", "km"),
    ("hours", "h"),
]


def _multiples(reading, interval):
    """How many multiples of the interval the reading has reached."""
    return floor(float_round(reading / interval, precision_digits=6))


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
        "fleet.preventive.plan.cycle",
        "plan_id",
        string="Maintenance Cycles",
        copy=True,
    )

    _sql_constraints = [
        (
            "nonnegative_margins",
            "CHECK(warning_margin >= 0 AND tolerance_margin >= 0)",
            "The warning and tolerance margins must be greater than or equal to zero.",
        ),
    ]

    def _main_interval(self):
        """Interval of the basic cycle, which sets the pace of the services."""
        self.ensure_one()
        return min(self.cycle_ids.mapped("interval"))

    def _next_milestone(self, reading):
        # Each service restarts the count from where it was done.
        self.ensure_one()
        return reading + self._main_interval()

    def _cycles_due(self, reading, previous=None):
        """Cycles with a multiple of their interval after the previous service.

        The packages follow the odometer, so one that falls between two services
        is done at the first service after it. Without a previous service, the
        window is one main interval long.
        """
        self.ensure_one()
        cycles = self.env["fleet.preventive.plan.cycle"]
        if not reading or not self.cycle_ids:
            return cycles
        if previous is None:
            previous = max(reading - self._main_interval(), 0)
        return self.cycle_ids.filtered(
            lambda cycle: _multiples(reading, cycle.interval)
            > _multiples(previous, cycle.interval)
        )

    def _cycles_at_milestone(self, reading, previous=None):
        self.ensure_one()
        if not reading:
            return self.env["fleet.preventive.plan.cycle"]
        # A target short of the main interval still gets the basic service.
        return (
            self._cycles_due(reading, previous) or self.cycle_ids.sorted("interval")[:1]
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

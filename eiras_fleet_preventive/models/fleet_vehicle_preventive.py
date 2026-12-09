# Copyright 2026 - TODAY, Escodoo
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from math import isfinite

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools.float_utils import float_compare

PREVENTIVE_STATUSES = [
    ("overdue", "Overdue"),
    ("tolerance", "Within tolerance"),
    ("to_schedule", "Schedule a stop"),
    ("missing", "Missing data"),
    ("ok", "OK"),
]
PREVENTIVE_PRIORITIES = {
    status: priority for priority, (status, _) in enumerate(PREVENTIVE_STATUSES)
}
ALERT_STATUSES = {"overdue", "tolerance", "to_schedule"}
ACTIVITY_TYPE = "eiras_fleet_preventive.mail_activity_type_preventive"


class FleetVehiclePreventive(models.Model):
    _name = "fleet.vehicle.preventive"
    _description = "Fleet preventive maintenance tracking"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _rec_name = "vehicle_id"
    _order = "priority, category_id, balance, id"

    active = fields.Boolean(default=True)
    vehicle_id = fields.Many2one(
        "fleet.vehicle",
        required=True,
        index=True,
        ondelete="cascade",
        tracking=True,
    )
    vehicle_active = fields.Boolean(
        related="vehicle_id.active", string="Vehicle Active", store=True
    )
    company_id = fields.Many2one(
        related="vehicle_id.company_id", store=True, index=True
    )
    category_id = fields.Many2one(
        "fleet.vehicle.model.category", compute="_compute_category_id", store=True
    )
    model_id = fields.Many2one(related="vehicle_id.model_id")
    location = fields.Char(
        related="vehicle_id.location", string="Location / work site", store=True
    )
    plan_override_id = fields.Many2one(
        "fleet.preventive.plan",
        string="Vehicle Plan Override",
        domain=[("cycle_ids", "!=", False)],
        ondelete="restrict",
    )
    plan_id = fields.Many2one(
        "fleet.preventive.plan", compute="_compute_plan_id", store=True
    )
    responsible_id = fields.Many2one(
        "res.users",
        string="Alert Recipient Override",
        domain=lambda self: [
            ("share", "=", False),
            ("groups_id", "in", self.env.ref("fleet.fleet_group_manager").ids),
        ],
        help="By default, alerts are assigned to the vehicle's fleet manager.",
        tracking=True,
    )
    alert_user_id = fields.Many2one(
        "res.users", string="Alert Recipient", compute="_compute_alert_user_id"
    )
    # What the last alert reported, so that dismissing it is respected.
    alert_key = fields.Char(string="Last Alert Reference", readonly=True, copy=False)
    unit = fields.Selection(related="plan_id.unit")
    target_reading = fields.Float(
        string="Initial Service Target",
        tracking=True,
        help="Enter the first pending milestone confirmed from the vehicle's service "
        "history. Changing it restarts the schedule from this value.",
    )
    target_revision = fields.Integer(
        string="Schedule Revision", default=0, readonly=True, copy=False
    )
    next_service_reading = fields.Float(
        string="Next Service Target", compute="_compute_next_service", store=True
    )
    next_cycle_ids = fields.Many2many(
        "fleet.preventive.plan.cycle",
        string="Upcoming Cycles",
        compute="_compute_next_cycle_ids",
    )
    request_ids = fields.One2many(
        "maintenance.request", "fleet_preventive_id", string="Maintenance Requests"
    )
    last_reading_id = fields.Many2one(
        "fleet.vehicle.odometer", compute="_compute_last_reading_id", store=True
    )
    current_reading = fields.Float(
        string="Current Reading", related="last_reading_id.value", store=True
    )
    reading_date = fields.Date(related="last_reading_id.date")
    balance = fields.Float(
        string="Remaining Usage",
        compute="_compute_status",
        store=True,
        group_operator=False,
    )
    status = fields.Selection(
        PREVENTIVE_STATUSES, compute="_compute_status", store=True, index=True
    )
    priority = fields.Integer(compute="_compute_status", store=True)

    _sql_constraints = [
        (
            "unique_vehicle",
            "UNIQUE(vehicle_id)",
            "A vehicle can have only one preventive maintenance record.",
        ),
        (
            "nonnegative_target",
            "CHECK(target_reading >= 0)",
            "The next service target must be greater than or equal to zero.",
        ),
    ]

    @api.depends("vehicle_id.category_id", "vehicle_id.model_id.category_id")
    def _compute_category_id(self):
        for tracking in self:
            vehicle = tracking.vehicle_id
            tracking.category_id = vehicle.category_id or vehicle.model_id.category_id

    @api.depends("plan_override_id", "category_id.preventive_plan_id")
    def _compute_plan_id(self):
        for tracking in self:
            tracking.plan_id = (
                tracking.plan_override_id or tracking.category_id.preventive_plan_id
            )

    @api.depends("responsible_id", "vehicle_id.manager_id")
    def _compute_alert_user_id(self):
        for tracking in self:
            tracking.alert_user_id = (
                tracking.responsible_id or tracking.vehicle_id.manager_id
            )

    @api.depends(
        "vehicle_id.preventive_odometer_ids",
        "vehicle_id.preventive_odometer_ids.date",
        "vehicle_id.preventive_odometer_ids.value",
    )
    def _compute_last_reading_id(self):
        odometers = self.env["fleet.vehicle.odometer"]
        for tracking in self:
            tracking.last_reading_id = odometers.search(
                [
                    ("vehicle_id", "=", tracking.vehicle_id.id),
                    ("date", "!=", False),
                    ("value", ">=", 0),
                ],
                order="date desc, id desc",
                limit=1,
            )

    @api.constrains("target_reading")
    def _check_finite_target_reading(self):
        if any(not isfinite(tracking.target_reading) for tracking in self):
            raise ValidationError(
                _("The initial service target must be a finite number.")
            )

    @api.onchange("target_reading")
    def _onchange_target_reading(self):
        # Preview what write() will do before the record is saved.
        changed = float_compare(
            self.target_reading, self._origin.target_reading, precision_digits=6
        )
        self.target_revision = self._origin.target_revision + bool(changed)

    @api.depends(
        "target_reading",
        "target_revision",
        "plan_id.unit",
        "plan_id.cycle_ids.interval",
        "request_ids.fleet_preventive_plan_id.unit",
        "request_ids.fleet_preventive_target",
        "request_ids.fleet_preventive_revision",
        "request_ids.stage_id.done",
        "request_ids.archive",
    )
    def _compute_next_service(self):
        for tracking in self:
            plan = tracking.plan_id
            completed = tracking.request_ids._filtered_completed_preventive().filtered(
                lambda request, revision=tracking.target_revision: (
                    request.fleet_preventive_revision == revision
                )
            )
            target = tracking.target_reading
            if completed:
                # Services done under another plan still count, in the same unit.
                readings = completed.filtered(
                    lambda request, unit=plan.unit: (
                        request.fleet_preventive_unit == unit
                    )
                ).mapped("fleet_preventive_target")
                if plan.cycle_ids and readings:
                    target = max(target, plan._next_milestone(max(readings)))
                else:
                    # The history cannot be carried over: a new target is needed.
                    target = 0
            tracking.next_service_reading = target

    def _last_service_reading(self):
        """Target of the last service done in the current schedule, if any."""
        self.ensure_one()
        completed = self.request_ids._filtered_completed_preventive().filtered(
            lambda request: (
                request.fleet_preventive_revision == self.target_revision
                and request.fleet_preventive_unit == self.plan_id.unit
            )
        )
        return max(completed.mapped("fleet_preventive_target"), default=None)

    def _cycles_due(self):
        self.ensure_one()
        return self.plan_id._cycles_due(
            self.next_service_reading, self._last_service_reading()
        )

    @api.depends(
        "next_service_reading",
        "target_revision",
        "plan_id.unit",
        "plan_id.cycle_ids.interval",
        "request_ids.fleet_preventive_target",
        "request_ids.fleet_preventive_revision",
        "request_ids.stage_id.done",
        "request_ids.archive",
    )
    def _compute_next_cycle_ids(self):
        for tracking in self:
            plan = tracking.plan_id
            tracking.next_cycle_ids = (
                plan._cycles_at_milestone(
                    tracking.next_service_reading, tracking._last_service_reading()
                )
                if plan
                else False
            )

    @api.depends(
        "current_reading",
        "last_reading_id",
        "next_service_reading",
        "plan_id.unit",
        "plan_id.warning_margin",
        "plan_id.tolerance_margin",
        "vehicle_id.odometer_unit",
    )
    def _compute_status(self):
        for tracking in self:
            plan = tracking.plan_id
            has_compatible_reading = tracking.last_reading_id and (
                plan.unit == "hours" or tracking.vehicle_id.odometer_unit == plan.unit
            )
            if has_compatible_reading and tracking.next_service_reading > 0:
                balance = tracking.next_service_reading - tracking.current_reading
                status = tracking._status_for_balance(balance)
            else:
                balance = 0
                status = "missing"
            tracking.balance = balance
            tracking.status = status
            tracking.priority = PREVENTIVE_PRIORITIES[status]

    def _status_for_balance(self, balance):
        precision = 6
        overdue = float_compare(
            balance, -self.plan_id.tolerance_margin, precision_digits=precision
        )
        if overdue < 0:
            return "overdue"
        if float_compare(balance, 0, precision_digits=precision) <= 0:
            return "tolerance"
        warning = float_compare(
            balance, self.plan_id.warning_margin, precision_digits=precision
        )
        if warning <= 0:
            return "to_schedule"
        return "ok"

    def write(self, vals):
        if "target_reading" not in vals:
            return super().write(vals)
        new_target = vals["target_reading"] or 0.0
        changed = self.filtered(
            lambda tracking: float_compare(
                tracking.target_reading, new_target, precision_digits=6
            )
        )
        if changed.sudo().request_ids.filtered(
            lambda request: not request.archive and not request.stage_id.done
        ):
            raise UserError(
                _(
                    "Close or cancel the open preventive request before changing "
                    "the service target."
                )
            )
        result = super(FleetVehiclePreventive, self - changed).write(vals)
        for tracking in changed:
            # A new target restarts the schedule: earlier orders are history only.
            super(FleetVehiclePreventive, tracking).write(
                dict(vals, target_revision=tracking.target_revision + 1)
            )
        return result

    def _check_plan_has_cycles(self):
        self.ensure_one()
        if not self.plan_id.cycle_ids:
            raise UserError(
                _(
                    "The plan %s has no maintenance cycles. Choose a plan with cycles "
                    "before opening a preventive request.",
                    self.plan_id.display_name,
                )
            )

    def action_open_preventive_request(self):
        self.ensure_one()
        self.check_access_rights("write")
        self.check_access_rule("write")

        Request = self.env["maintenance.request"]
        open_request = Request.search(
            [
                ("fleet_preventive_id", "=", self.id),
                ("archive", "=", False),
                ("stage_id.done", "=", False),
            ],
            order="id",
            limit=1,
        )
        if not open_request:
            if self.plan_id:
                self._check_plan_has_cycles()
            if not self.active or not self.vehicle_active or self.status == "missing":
                raise UserError(
                    _(
                        "Set a plan and a service target, and log a compatible "
                        "reading for an active vehicle."
                    )
                )
            open_request = Request.search(
                [
                    ("fleet_preventive_id", "=", self.id),
                    ("fleet_preventive_plan_id", "=", self.plan_id.id),
                    ("fleet_preventive_target", "=", self.next_service_reading),
                    ("fleet_preventive_revision", "=", self.target_revision),
                ],
                limit=1,
            )
        if not open_request:
            company = self.company_id or self.env.company
            Request = Request.with_company(company)
            team = self.env["maintenance.team"].search(
                [("company_id", "=", company.id)], limit=1
            ) or self.env["maintenance.team"].search(
                [("company_id", "=", False)], limit=1
            )
            if not team:
                raise UserError(
                    _("Set up a maintenance team for the vehicle's company.")
                )
            open_request = Request.create(
                {
                    "fleet_preventive_id": self.id,
                    "company_id": company.id,
                    "maintenance_team_id": team.id,
                }
            )
        return {
            "type": "ir.actions.act_window",
            "name": _("Preventive Maintenance Request"),
            "res_model": Request._name,
            "res_id": open_request.id,
            "view_mode": "form",
            "target": "current",
        }

    @api.model
    def _cron_sync_preventive_activities(self):
        activity_type = self.env.ref(ACTIVITY_TYPE)
        activities = self.env["mail.activity"].search(
            [
                ("res_model", "=", self._name),
                ("activity_type_id", "=", activity_type.id),
                ("automated", "=", True),
            ]
        )
        activities_by_tracking = {activity.res_id: activity for activity in activities}
        candidates = self.search(
            [("vehicle_active", "=", True), ("status", "in", list(ALERT_STATUSES))]
        )
        manager_group = self.env.ref("fleet.fleet_group_manager")
        alerted = self.browse()
        for tracking in candidates:
            user = tracking.alert_user_id
            if (
                not user.active
                or manager_group not in user.groups_id
                or (tracking.company_id and tracking.company_id not in user.company_ids)
            ):
                continue
            activity = activities_by_tracking.pop(tracking.id, False)
            localized_env = tracking.with_context(lang=user.lang).env
            labels = dict(self._fields["status"]._description_selection(localized_env))
            summary = labels[tracking.status]
            alert_key = "{}:{}:{}:{}".format(
                tracking.target_revision,
                tracking.next_service_reading,
                tracking.status,
                user.id,
            )
            is_news = tracking.alert_key != alert_key
            if activity:
                if activity.user_id != user or activity.summary != summary:
                    activity.write({"user_id": user.id, "summary": summary})
            elif is_news:
                tracking.activity_schedule(
                    ACTIVITY_TYPE, summary=summary, user_id=user.id
                )
            if is_news:
                tracking.alert_key = alert_key
            alerted |= tracking
        self.env["mail.activity"].browse(
            [activity.id for activity in activities_by_tracking.values()]
        ).unlink()
        # Without a pending alert, the same situation counts as new if it returns.
        previous = self.with_context(active_test=False).search(
            [("alert_key", "!=", False)]
        )
        (previous - alerted).write({"alert_key": False})

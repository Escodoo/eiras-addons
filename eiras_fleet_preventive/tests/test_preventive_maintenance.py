# Copyright 2026 - TODAY, Escodoo
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import Form, TransactionCase, new_test_user

from ..models.fleet_vehicle_preventive import ACTIVITY_TYPE


class TestPreventiveMaintenance(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tracking_model = cls.env["fleet.vehicle.preventive"]
        cls.odometer_model = cls.env["fleet.vehicle.odometer"]
        cls.kilometer_plan = cls.env.ref(
            "eiras_fleet_preventive.fleet_preventive_plan_kilometers"
        )
        cls.hour_plan = cls.env.ref(
            "eiras_fleet_preventive.fleet_preventive_plan_hours"
        )
        cls.manager = new_test_user(
            cls.env, login="preventive_manager", groups="fleet.fleet_group_manager"
        )
        category = cls.env["fleet.vehicle.model.category"].create(
            {"name": "Medium utility", "preventive_plan_id": cls.kilometer_plan.id}
        )
        brand = cls.env["fleet.vehicle.model.brand"].create({"name": "Test fleet"})
        cls.vehicle_model = cls.env["fleet.vehicle.model"].create(
            {"name": "Utility", "brand_id": brand.id, "category_id": category.id}
        )
        cls.vehicle = cls.env["fleet.vehicle"].create(
            {
                "model_id": cls.vehicle_model.id,
                "license_plate": "CC17",
                "manager_id": cls.manager.id,
                "location": "MANUTENÇÃO GERAL",
            }
        )
        cls.tracking = cls.tracking_model.create(
            {"vehicle_id": cls.vehicle.id, "target_reading": 150000}
        )

    def _log_reading(self, value, date="2026-11-23"):
        return self.odometer_model.create(
            {"vehicle_id": self.vehicle.id, "date": date, "value": value}
        )

    def _activities(self):
        activity_type = self.env.ref(ACTIVITY_TYPE)
        return self.tracking.activity_ids.filtered(
            lambda activity: activity.activity_type_id == activity_type
        )

    def _use_official_plan(self, code, target):
        plan = self.env.ref(f"eiras_fleet_preventive.fleet_preventive_plan_{code}")
        self.tracking.category_id.preventive_plan_id = plan
        self.tracking.target_reading = target
        return plan

    def _open_request(self):
        action = self.tracking.with_user(self.manager).action_open_preventive_request()
        return self.env["maintenance.request"].browse(action["res_id"])

    def test_light_cycles_and_maintenance_request(self):
        plan = self._use_official_plan("light", 60000)
        self._log_reading(59900)
        self.assertEqual(
            self.tracking.next_cycle_ids.mapped("interval"), [10000, 20000, 60000]
        )

        request = self._open_request()
        self.assertEqual(self._open_request(), request)
        self.assertEqual(request.maintenance_type, "preventive")
        self.assertEqual(request.fleet_preventive_vehicle_id, self.vehicle)
        self.assertEqual(request.fleet_preventive_plan_id, plan)
        self.assertEqual(request.fleet_preventive_target, 60000)
        self.assertEqual(request.description.count("<li>"), 17)
        self.assertIn("Sincronismo e tensores", request.description)
        self.assertEqual(self.tracking.next_service_reading, 60000)

        technician = new_test_user(
            self.env,
            login="preventive_technician",
            groups="maintenance.group_equipment_manager",
        )
        repaired = self.env.ref("maintenance.stage_3")
        request.with_user(technician).stage_id = repaired
        self.assertEqual(self.tracking.next_service_reading, 70000)
        self.assertEqual(self.tracking.next_cycle_ids.mapped("interval"), [10000])
        self.assertEqual(self.tracking.status, "ok")
        self.assertEqual(request.fleet_preventive_target, 60000)
        self.assertEqual(self._open_request().fleet_preventive_target, 70000)

    def test_heavy_cycles_and_cancelled_request(self):
        self._use_official_plan("heavy", 100000)
        self._log_reading(101500)
        self.assertEqual(
            self.tracking.next_cycle_ids.mapped("interval"), [20000, 100000]
        )
        request = self._open_request()
        self.assertEqual(request.description.count("<li>"), 12)
        self.assertNotIn("Secador ar", request.description)
        request.archive_equipment_request()
        self.assertEqual(self._open_request(), request)
        self.assertEqual(self.tracking.next_service_reading, 100000)
        request.reset_equipment_request()
        request.stage_id = self.env.ref("maintenance.stage_4")
        self.assertEqual(self.tracking.next_service_reading, 100000)
        request.stage_id = self.env.ref("maintenance.stage_3")
        self.assertEqual(self.tracking.next_service_reading, 120000)
        self.assertEqual(
            self.tracking.next_cycle_ids.mapped("interval"), [20000, 60000]
        )

    def test_hours_cycles_and_unlinked_corrective_request(self):
        self._use_official_plan("yellow", 5000)
        self._log_reading(5001)
        self.assertEqual(
            self.tracking.next_cycle_ids.mapped("interval"), [500, 1000, 5000]
        )
        request = self._open_request()
        self.assertEqual(request.fleet_preventive_unit, "hours")
        with self.assertRaises(ValidationError):
            request.maintenance_type = "corrective"
        corrective = self.env["maintenance.request"].create(
            {"name": "Corrective repair"}
        )
        self.assertEqual(corrective.maintenance_type, "corrective")
        self.assertFalse(corrective.fleet_preventive_id)
        request.stage_id = self.env.ref("maintenance.stage_3")
        self.assertEqual(self.tracking.next_service_reading, 5500)

    def test_cc17_and_kilometer_boundaries(self):
        self.assertEqual(self.tracking.status, "missing")
        self.assertEqual(self.tracking.plan_id, self.kilometer_plan)
        self.assertEqual(self.tracking.location, "MANUTENÇÃO GERAL")
        reading = self._log_reading(148604)
        self.assertEqual(self.tracking.current_reading, 148604)
        self.assertEqual(self.tracking.balance, 1396)
        self.assertEqual(self.tracking.status, "to_schedule")
        for value, status in (
            (147999, "ok"),
            (148000, "to_schedule"),
            (150000, "tolerance"),
            (151000, "tolerance"),
            (151001, "overdue"),
        ):
            with self.subTest(value=value):
                reading.value = value
                self.assertEqual(self.tracking.status, status)

    def test_confirmed_vehicle_exceptions_keep_category_plans(self):
        for code, category_code, interval, reading, target, status in (
            ("CB07", "heavy", 10000, 514484, 510000, "overdue"),
            ("CC32", "medium", 15000, 25245, 30000, "ok"),
            ("CC33", "medium", 15000, 16438, 15000, "overdue"),
        ):
            with self.subTest(vehicle=code):
                category_plan = self.env.ref(
                    f"eiras_fleet_preventive.fleet_preventive_plan_{category_code}"
                )
                category = self.env["fleet.vehicle.model.category"].create(
                    {
                        "name": f"Exception test {code}",
                        "preventive_plan_id": category_plan.id,
                    }
                )
                vehicle = self.env["fleet.vehicle"].create(
                    {
                        "model_id": self.vehicle_model.id,
                        "license_plate": code,
                        "category_id": category.id,
                        "manager_id": self.manager.id,
                    }
                )
                basic_cycle = category_plan.cycle_ids[:1]
                exception = self.env["fleet.preventive.plan"].create(
                    {
                        "name": f"Internal test plan for {code}",
                        "unit": category_plan.unit,
                        "warning_margin": category_plan.warning_margin,
                        "tolerance_margin": category_plan.tolerance_margin,
                        "cycle_ids": [
                            Command.create(
                                {
                                    "name": basic_cycle.name,
                                    "interval": interval,
                                    "checklist": basic_cycle.checklist,
                                }
                            )
                        ],
                    }
                )
                tracking = self.tracking_model.with_user(self.manager).create(
                    {
                        "vehicle_id": vehicle.id,
                        "plan_override_id": exception.id,
                        "target_reading": target,
                    }
                )
                self.odometer_model.create({"vehicle_id": vehicle.id, "value": reading})

                self.assertEqual(category.preventive_plan_id, category_plan)
                self.assertEqual(tracking.plan_id, exception)
                self.assertEqual(tracking.status, status)
                self.assertEqual(tracking.balance, target - reading)

                action = tracking.action_open_preventive_request()
                request = self.env["maintenance.request"].browse(action["res_id"])
                self.assertEqual(request.fleet_preventive_plan_id, exception)
                self.assertEqual(request.fleet_preventive_target, target)
                self.assertIn("<li>", request.description)
                request.stage_id = self.env.ref("maintenance.stage_3")
                self.assertEqual(tracking.next_service_reading, target + interval)

    def test_latest_dated_reading_and_removal(self):
        first = self._log_reading(147000, "2026-11-22")
        latest = self._log_reading(148604)
        self._log_reading(155000, "2026-11-21")
        self.assertEqual(self.tracking.current_reading, 148604)
        self.assertEqual(self.tracking.status, "to_schedule")
        latest.unlink()
        self.assertEqual(self.tracking.last_reading_id, first)
        self.assertEqual(self.tracking.status, "ok")
        replacement = self._log_reading(150500, "2026-11-22")
        self.assertEqual(self.tracking.last_reading_id, replacement)
        self.assertEqual(self.tracking.status, "tolerance")

    def test_hours_use_the_configured_plan_unit(self):
        self.tracking.write(
            {"plan_override_id": self.hour_plan.id, "target_reading": 1000}
        )
        reading = self._log_reading(950)
        self.assertEqual(self.vehicle.odometer_unit, "kilometers")
        self.assertEqual(self.tracking.unit, "hours")
        self.assertEqual(self.tracking.balance, 50)
        for value, status in (
            (949.9, "ok"),
            (950, "to_schedule"),
            (1000, "tolerance"),
            (1050, "tolerance"),
            (1050.1, "overdue"),
        ):
            with self.subTest(value=value):
                reading.value = value
                self.assertEqual(self.tracking.status, status)

    def test_incompatible_unit_and_missing_target(self):
        self._log_reading(148604)
        self.vehicle.odometer_unit = "miles"
        self.assertEqual(self.tracking.status, "missing")
        self.vehicle.odometer_unit = "kilometers"
        self.assertEqual(self.tracking.status, "to_schedule")
        self.tracking.target_reading = 0
        self.assertEqual(self.tracking.status, "missing")

    def test_vehicle_category_overrides_model_category(self):
        category = self.env["fleet.vehicle.model.category"].create(
            {"name": "Hours category", "preventive_plan_id": self.hour_plan.id}
        )
        self.vehicle.category_id = category
        self.assertEqual(self.tracking.category_id, category)
        self.assertEqual(self.tracking.plan_id, self.hour_plan)

    def test_activity_reused_and_removed_when_tracking_changes(self):
        self._log_reading(148604)
        self.tracking_model._cron_sync_preventive_activities()
        activity = self._activities()
        self.assertEqual(len(activity), 1)
        self.assertEqual(activity.user_id, self.manager)
        first_summary = activity.summary

        self._log_reading(151001)
        self.tracking_model._cron_sync_preventive_activities()
        self.assertEqual(self._activities(), activity)
        self.assertNotEqual(activity.summary, first_summary)

        self.tracking.target_reading = 160000
        self.tracking_model._cron_sync_preventive_activities()
        self.assertFalse(self._activities())

    def test_recipient_override_and_archived_vehicle(self):
        other_manager = new_test_user(
            self.env, login="preventive_override", groups="fleet.fleet_group_manager"
        )
        self._log_reading(148604)
        self.tracking.responsible_id = other_manager
        self.tracking_model._cron_sync_preventive_activities()
        self.assertEqual(self._activities().user_id, other_manager)
        self.vehicle.active = False
        self.tracking_model._cron_sync_preventive_activities()
        self.assertFalse(self._activities())

    def test_visibility_follows_fleet_driver_and_company(self):
        driver = new_test_user(
            self.env, login="preventive_driver", groups="fleet.fleet_group_user"
        )
        tracking_domain = [("id", "=", self.tracking.id)]
        driver_model = self.tracking_model.with_user(driver)
        self.assertFalse(driver_model.search(tracking_domain))
        self.vehicle.driver_id = driver.partner_id
        self.assertEqual(driver_model.search(tracking_domain).ids, self.tracking.ids)
        with self.assertRaises(AccessError):
            self.tracking.with_user(driver).write({"target_reading": 1})

        company = self.env["res.company"].create({"name": "Other test fleet company"})
        manager_model = self.tracking_model.with_user(self.manager)
        self.assertTrue(manager_model.search(tracking_domain))
        self.vehicle.company_id = company
        self.assertFalse(driver_model.search(tracking_domain))
        self.assertFalse(manager_model.search(tracking_domain))

    def _repair(self, request):
        request.stage_id = self.env.ref("maintenance.stage_3")
        return request

    def _completed_light_request(self, target=60000):
        self._use_official_plan("light", target)
        self._log_reading(59900)
        return self._repair(self._open_request())

    def test_plan_change_keeps_completed_history(self):
        self._completed_light_request()
        self._repair(self._open_request())
        self.tracking.category_id.preventive_plan_id = self.env.ref(
            "eiras_fleet_preventive.fleet_preventive_plan_medium"
        )
        self.assertEqual(self.tracking.next_service_reading, 80000)

    def test_open_request_counts_after_plan_change(self):
        self._use_official_plan("light", 60000)
        self._log_reading(59900)
        request = self._open_request()
        self.tracking.category_id.preventive_plan_id = self.env.ref(
            "eiras_fleet_preventive.fleet_preventive_plan_heavy"
        )
        self.assertEqual(self._open_request(), request)
        self._repair(request)
        self.assertEqual(self.tracking.next_service_reading, 80000)

    def test_history_in_another_unit_requires_a_new_target(self):
        self._completed_light_request()
        self.tracking.category_id.preventive_plan_id = self.env.ref(
            "eiras_fleet_preventive.fleet_preventive_plan_yellow"
        )
        self.assertEqual(self.tracking.next_service_reading, 0)
        self.assertEqual(self.tracking.status, "missing")
        self.tracking.target_reading = 5000
        self.assertEqual(self.tracking.next_service_reading, 5000)

    def test_target_can_be_corrected_after_completion(self):
        self._completed_light_request(600000)
        self.assertEqual(self.tracking.next_service_reading, 610000)
        self.tracking.with_user(self.manager).target_reading = 70000
        self.assertEqual(self.tracking.next_service_reading, 70000)
        request = self._open_request()
        self.assertEqual(request.fleet_preventive_target, 70000)
        self._repair(request)
        self.assertEqual(self.tracking.next_service_reading, 80000)

    def test_form_previews_a_corrected_target_before_saving(self):
        self._completed_light_request(600000)
        with Form(self.tracking) as form:
            form.target_reading = 70000
            self.assertEqual(form.next_service_reading, 70000)
            form.target_reading = 600000
            self.assertEqual(form.next_service_reading, 610000)
        self.assertEqual(self.tracking.next_service_reading, 610000)

    def test_corrected_target_can_repeat_a_completed_milestone(self):
        first = self._completed_light_request()
        self.tracking.target_reading = 50000
        self.tracking.target_reading = 60000
        request = self._open_request()
        self.assertNotEqual(request, first)
        self.assertEqual(request.fleet_preventive_target, 60000)

    def test_rewriting_the_same_target_keeps_history(self):
        self._completed_light_request()
        self.tracking.target_reading = 60000
        self.assertEqual(self.tracking.next_service_reading, 70000)

    def test_target_is_locked_while_a_request_is_open(self):
        self._use_official_plan("light", 60000)
        self._log_reading(59900)
        self._open_request()
        with self.assertRaises(UserError):
            self.tracking.target_reading = 70000

    def test_plan_without_cycles_cannot_open_a_request(self):
        self._log_reading(148604)
        self.assertEqual(self.tracking.status, "to_schedule")
        with self.assertRaises(UserError):
            self._open_request()
        with self.assertRaises(UserError):
            self.env["maintenance.request"].create(
                {"name": "No cycles", "fleet_preventive_id": self.tracking.id}
            )
        self.assertFalse(self.tracking.request_ids)

    def test_history_moved_to_a_plan_without_cycles_has_no_target(self):
        self._completed_light_request()
        self.tracking.category_id.preventive_plan_id = self.kilometer_plan
        self.assertEqual(self.tracking.next_service_reading, 0)
        self.assertEqual(self.tracking.status, "missing")

    def test_completed_request_cannot_be_deleted_or_cancelled(self):
        technician = new_test_user(
            self.env, login="preventive_plain", groups="base.group_user"
        )
        request = self._completed_light_request()
        request.user_id = technician
        for user in (technician, self.manager):
            with self.subTest(user=user.login):
                with self.assertRaises(UserError):
                    request.with_user(user).unlink()
                with self.assertRaises(UserError):
                    request.with_user(user).archive_equipment_request()
        self.assertEqual(self.tracking.next_service_reading, 70000)

    def test_only_fleet_manager_reopens_a_completed_request(self):
        technician = new_test_user(
            self.env, login="preventive_plain", groups="base.group_user"
        )
        request = self._completed_light_request()
        request.user_id = technician
        with self.assertRaises(AccessError):
            request.with_user(technician).reset_equipment_request()
        with self.assertRaises(AccessError):
            request.with_user(technician).stage_id = self.env.ref("maintenance.stage_4")
        self.assertEqual(self.tracking.next_service_reading, 70000)
        request.with_user(self.manager).reset_equipment_request()
        self.assertEqual(self.tracking.next_service_reading, 60000)

    def test_old_request_cannot_be_reopened_over_a_newer_one(self):
        first = self._completed_light_request()
        self.tracking.target_reading = 50000
        self.tracking.target_reading = 60000
        newer = self._open_request()
        with self.assertRaises(UserError) as raised:
            first.with_user(self.manager).reset_equipment_request()

        self.assertIs(type(raised.exception), UserError)
        self.assertTrue(first.done)
        self.assertEqual(self._open_request(), newer)

    def test_plain_technician_can_complete_an_open_request(self):
        technician = new_test_user(
            self.env, login="preventive_plain", groups="base.group_user"
        )
        self._use_official_plan("light", 60000)
        self._log_reading(59900)
        request = self._open_request()
        request.user_id = technician
        self._repair(request.with_user(technician))
        self.assertEqual(self.tracking.next_service_reading, 70000)

    def test_reopened_old_request_does_not_rewind_a_corrected_target(self):
        request = self._completed_light_request()
        self.tracking.target_reading = 120000
        request.with_user(self.manager).reset_equipment_request()
        self.assertEqual(self._open_request(), request)
        self._repair(request)
        self.assertEqual(self.tracking.next_service_reading, 120000)

    def test_completed_request_cannot_be_reopened_beside_an_open_one(self):
        first = self._completed_light_request()
        second = self._open_request()
        with self.assertRaises(UserError):
            first.with_user(self.manager).reset_equipment_request()
        with self.assertRaises(UserError):
            first.with_user(self.manager).stage_id = self.env.ref("maintenance.stage_1")
        self.assertTrue(first.stage_id.done)
        self.assertEqual(self.tracking.next_service_reading, 70000)
        self.assertEqual(self._open_request(), second)

        second.archive_equipment_request()
        first.with_user(self.manager).reset_equipment_request()
        self.assertEqual(self.tracking.next_service_reading, 60000)

    def test_second_open_request_is_refused_after_a_plan_change(self):
        self._use_official_plan("light", 60000)
        self._log_reading(59900)
        cancelled = self._open_request()
        cancelled.archive_equipment_request()
        self.tracking.plan_override_id = self.env.ref(
            "eiras_fleet_preventive.fleet_preventive_plan_medium"
        )
        newer = self._open_request()
        self.assertNotEqual(newer, cancelled)
        with self.assertRaises(UserError):
            cancelled.with_user(self.manager).reset_equipment_request()
        self.assertTrue(cancelled.archive)

        self.tracking.plan_override_id = self.env.ref(
            "eiras_fleet_preventive.fleet_preventive_plan_heavy"
        )
        with self.assertRaises(UserError):
            self.env["maintenance.request"].create(
                {"name": "Duplicate", "fleet_preventive_id": self.tracking.id}
            )
        self.assertEqual(self.tracking.request_ids, cancelled | newer)

    def test_target_below_the_main_interval_lists_the_basic_services_with_a_note(self):
        self._use_official_plan("light", 5000)
        self._log_reading(4800)
        self.assertEqual(self.tracking.next_cycle_ids.mapped("interval"), [10000])
        request = self._open_request()
        self.assertEqual(request.description.count("<li>"), 8)
        # The warning about the milestone comes before the usual [T] note.
        self.assertEqual(request.description.count("<p>"), 2)

    def test_next_service_adds_the_main_interval_to_the_last_one(self):
        self._use_official_plan("heavy", 230000)
        self._log_reading(228500)
        self.assertEqual(self.tracking.next_cycle_ids.mapped("interval"), [20000])
        request = self._open_request()
        self.assertEqual(request.description.count("<li>"), 8)
        self.assertEqual(request.description.count("<p>"), 1)

        self._repair(request)
        # An off-grid target stays as set, and the 60,000 km package is not skipped.
        self.assertEqual(self.tracking.next_service_reading, 250000)
        self.assertEqual(
            self.tracking.next_cycle_ids.mapped("interval"), [20000, 60000]
        )
        self.assertEqual(self._open_request().description.count("<li>"), 13)

    def _exception_plan(self, base_code, main_interval):
        base = self.env.ref(f"eiras_fleet_preventive.fleet_preventive_plan_{base_code}")
        plan = base.copy({"name": f"Exception {base_code} {main_interval}"})
        plan.cycle_ids[:1].interval = main_interval
        self.tracking.plan_override_id = plan
        return plan

    def test_fifteen_thousand_km_exception_keeps_the_packages_by_odometer(self):
        self._exception_plan("medium", 15000)
        self.tracking.target_reading = 30000
        self._log_reading(29000)
        for target, intervals in (
            (30000, [15000, 20000]),
            (45000, [15000, 20000]),
            (60000, [15000, 20000, 60000]),
            (75000, [15000]),
        ):
            with self.subTest(target=target):
                self.assertEqual(self.tracking.next_service_reading, target)
                self.assertEqual(
                    self.tracking.next_cycle_ids.mapped("interval"), intervals
                )
                self._repair(self._open_request())

    def test_ten_thousand_km_heavy_exception_adds_the_packages_when_due(self):
        self._exception_plan("heavy", 10000)
        self.tracking.target_reading = 510000
        self._log_reading(509000)
        self.assertEqual(self.tracking.next_cycle_ids.mapped("interval"), [10000])
        self._repair(self._open_request())
        self.assertEqual(self.tracking.next_service_reading, 520000)

        self.tracking.target_reading = 600000
        self.assertEqual(
            self.tracking.next_cycle_ids.mapped("interval"), [10000, 60000, 100000]
        )

    def test_duplicated_plan_keeps_its_cycles(self):
        plan = self.env.ref("eiras_fleet_preventive.fleet_preventive_plan_heavy")
        duplicate = plan.copy()
        self.assertEqual(
            duplicate.cycle_ids.mapped("interval"), plan.cycle_ids.mapped("interval")
        )
        self.assertEqual(
            duplicate.cycle_ids.mapped("checklist"), plan.cycle_ids.mapped("checklist")
        )
        self.assertFalse(duplicate.cycle_ids & plan.cycle_ids)

    def test_cycles_tolerate_float_noise(self):
        plan = self.env.ref("eiras_fleet_preventive.fleet_preventive_plan_light")
        self.assertEqual(
            plan._cycles_due(59999.9999999, 50000.0).mapped("interval"),
            [10000, 20000, 60000],
        )

    def test_dismissed_alert_returns_only_when_it_changes(self):
        sync = self.tracking_model._cron_sync_preventive_activities
        self._log_reading(148604)
        sync()
        self._activities().action_feedback()
        sync()
        self.assertFalse(self._activities())

        # A worse status is news again; cancelling the activity also dismisses it.
        self._log_reading(151001)
        sync()
        self.assertEqual(len(self._activities()), 1)
        self._activities().unlink()
        sync()
        self.assertFalse(self._activities())

        # So is a new recipient or a new milestone.
        other_manager = new_test_user(
            self.env, login="preventive_other", groups="fleet.fleet_group_manager"
        )
        self.tracking.responsible_id = other_manager
        sync()
        self.assertEqual(self._activities().user_id, other_manager)
        self._activities().action_feedback()
        self.tracking.target_reading = 149000
        sync()
        self.assertEqual(len(self._activities()), 1)

        # Leaving the alert statuses forgets what was dismissed.
        self._activities().action_feedback()
        self._log_reading(140000)
        sync()
        self._log_reading(151001)
        sync()
        self.assertEqual(len(self._activities()), 1)

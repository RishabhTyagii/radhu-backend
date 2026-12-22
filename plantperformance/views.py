import statistics
import calendar
import datetime
from decimal import Decimal
from django.db.models import Sum, Count, Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response

from .models import PlantPerformanceDailyLog
from .serializers import PlantPerformanceDailyLogSerializer

# External app models
from hrms.models import Attendance, Department
from rawmaterial.models import MixingEntry
from cycletyres.models import CycleTyreEntry, CycleTyreDailyManualEntry
from stock.models import DailyEntry, DailyProductionManualEntry
from cycletube.models import CycleTubeEntry, CycleTubeDailyManualEntry
from cycletube.views import classify_tube_grade


def safe_div(n, d, decimals=2):
    try:
        if not d or float(d) == 0:
            return 0.0
        val = float(n) / float(d)
        return round(val, decimals)
    except Exception:
        return 0.0


def safe_float(v, decimals=2):
    if v is None:
        return 0.0
    try:
        return round(float(v), decimals)
    except Exception:
        return 0.0


def safe_int(v):
    if v is None:
        return 0
    try:
        return int(v)
    except Exception:
        return 0


def get_dept_attendance(att_qs, dept_names):
    """
    Given a queryset of attendance for a date, filter by matching department names
    and return (man_power, ot, ave_att)
    """
    matched = [a for a in att_qs if a.employee and a.employee.department and a.employee.department.name in dept_names]
    emp_ids = set(a.employee_id for a in matched)
    man_power = len(emp_ids)
    ot = sum(float(a.overtime_hours or 0) for a in matched)
    ave_att = round((man_power * 8.0 + ot) / 8.0, 2) if man_power > 0 or ot > 0 else 0.0
    return man_power, round(ot, 2), ave_att


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def daily_plant_performance(request):
    """
    Returns complete 78-column daily plant performance data for a selected month (YYYY-MM).
    """
    month_str = request.query_params.get("month")
    today = datetime.date.today()

    if month_str:
        try:
            year, month = map(int, month_str.split("-"))
        except ValueError:
            year, month = today.year, today.month
    else:
        year, month = today.year, today.month

    num_days = calendar.monthrange(year, month)[1]
    start_date = datetime.date(year, month, 1)
    end_date = datetime.date(year, month, num_days)

    # 1. Preload HRMS Attendance for the month
    attendances = (
        Attendance.objects.filter(
            date__range=[start_date, end_date],
            status__in=["Present", "Half Day", "Late"],
        )
        .select_related("employee__department")
    )
    att_by_date = {}
    for a in attendances:
        att_by_date.setdefault(a.date, []).append(a)

    # 2. Preload Mixing entries
    mixing_entries = {
        m.date: m for m in MixingEntry.objects.filter(date__range=[start_date, end_date])
    }

    # 3. Preload Cycle Tyre production entries (with tyre item weights)
    ct_entries = (
        CycleTyreEntry.objects.filter(
            entry_type="production", date__range=[start_date, end_date]
        )
        .exclude(bucket="rfm_stock")
        .exclude(tyre_item__size__iexact="RFM")
        .exclude(tyre_item__brand__icontains="Return From Market")
        .select_related("tyre_item")
    )
    ct_curing_by_date = {}
    ct_first_by_date = {}
    ct_second_by_date = {}
    ct_theo_by_date = {}
    ct_rejection_by_date = {}
    for entry in ct_entries:
        d = entry.date
        curing = entry.all_curing or entry.quantity or 0
        wt = float(entry.tyre_item.weight or 0) if entry.tyre_item else 0.0
        ct_curing_by_date[d] = ct_curing_by_date.get(d, 0) + curing
        ct_first_by_date[d] = ct_first_by_date.get(d, 0) + (entry.first_grade or 0)
        ct_second_by_date[d] = ct_second_by_date.get(d, 0) + (entry.second_grade or 0)
        ct_theo_by_date[d] = ct_theo_by_date.get(d, 0.0) + (curing * wt)
        ct_rejection_by_date[d] = ct_rejection_by_date.get(d, 0) + (entry.rejected_grade or 0)

    # 4. Preload Cycle Tyre manual entries
    ct_manual_entries = {
        m.date: m for m in CycleTyreDailyManualEntry.objects.filter(date__range=[start_date, end_date])
    }

    # 5. Preload Auto Tyre entries (DailyEntry)
    at_entries = (
        DailyEntry.objects.filter(
            entry_type="production", date__range=[start_date, end_date]
        )
        .exclude(bucket="rfm_ok_tyre")
        .select_related("tyre_item")
    )
    at_curing_by_date = {}
    at_first_by_date = {}
    at_second_by_date = {}
    at_theo_by_date = {}
    at_rejection_by_date = {}
    for entry in at_entries:
        d = entry.date
        curing = entry.all_curing or entry.production_tyre or entry.quantity or 0
        pt = entry.production_tyre or 0
        sec = entry.second_grade or 0
        thi = entry.third_grade or 0
        rep = entry.repair or 0
        if curing > 0 and pt > 0 and abs(curing - (pt + sec + thi)) <= max(rep, 5):
            first_qty = pt
        elif (entry.quantity or 0) > 0:
            first_qty = entry.quantity
        else:
            first_qty = max(0, curing - sec - thi - (entry.lose_tyre or 0))
        wt = float(entry.tyre_item.weight or 0) if entry.tyre_item else 0.0
        at_curing_by_date[d] = at_curing_by_date.get(d, 0) + curing
        at_first_by_date[d] = at_first_by_date.get(d, 0) + first_qty
        at_second_by_date[d] = at_second_by_date.get(d, 0) + (entry.second_grade or 0)
        at_theo_by_date[d] = at_theo_by_date.get(d, 0.0) + (curing * wt)
        at_rejection_by_date[d] = at_rejection_by_date.get(d, 0) + (entry.third_grade or 0)

    # 6. Preload Auto Tyre manual entries
    at_manual_entries = {
        m.date: m for m in DailyProductionManualEntry.objects.filter(date__range=[start_date, end_date])
    }

    # 7. Preload Cycle Tube production entries
    tube_entries = (
        CycleTubeEntry.objects.filter(
            entry_type="production", date__range=[start_date, end_date]
        )
        .exclude(bucket="rfm_stock")
        .exclude(tube_item__sku="CTBRFM1")
        .exclude(tube_item__size__iexact="RFM")
        .select_related("tube_item")
    )
    tube_prod_by_date = {}
    tube_first_by_date = {}
    tube_second_by_date = {}
    tube_third_by_date = {}
    tube_theo_by_date = {}
    for entry in tube_entries:
        d = entry.date
        qty = entry.quantity or 0
        wt = float(entry.tube_item.weight or 0) if entry.tube_item else 0.0
        grade = classify_tube_grade(entry)
        tube_prod_by_date[d] = tube_prod_by_date.get(d, 0) + qty
        if grade == "second":
            tube_second_by_date[d] = tube_second_by_date.get(d, 0) + qty
        elif grade == "third":
            tube_third_by_date[d] = tube_third_by_date.get(d, 0) + qty
        else:
            tube_first_by_date[d] = tube_first_by_date.get(d, 0) + qty
        tube_theo_by_date[d] = tube_theo_by_date.get(d, 0.0) + (qty * wt)

    # 8. Preload Cycle Tube manual entries
    tube_manual_entries = {
        m.date: m for m in CycleTubeDailyManualEntry.objects.filter(date__range=[start_date, end_date])
    }

    # 9. Preload PlantPerformanceDailyLog (manual overrides)
    perf_logs = {
        l.date: l for l in PlantPerformanceDailyLog.objects.filter(date__range=[start_date, end_date])
    }

    # Department name lists based on DB setup
    DEPT_WORKSHOP = ["Work Shop", "Workshop"]
    DEPT_BOILER = ["Boiler", "Office & Others", "Office & Others - Airbag", "Bid Wire & Boiler"]
    DEPT_MIXING = ["Chemical", "Mixing"]
    DEPT_CALENDER = ["Calender", "Patti"]
    DEPT_CT_CURING = ["Cycle Press"]
    DEPT_CT_PACKING = ["Tyre Packing C.Y.", "Cycle Tyre Packing"]
    DEPT_AUTO_BUILDING = ["Auto Tyre", "Bead Wire"]
    DEPT_AUTO_CURING = ["Curing Plant"]
    DEPT_TUBE_CURING = ["Tube Plant"]
    DEPT_TUBE_PACKING = ["Tube Packing & Fitting"]

    rows = []
    # For monthly totals / averages
    totals = {}

    for day in range(1, num_days + 1):
        cur_date = datetime.date(year, month, day)
        cur_date_str = cur_date.strftime("%Y-%m-%d")
        day_att = att_by_date.get(cur_date, [])
        log = perf_logs.get(cur_date)

        # 1. WORK SHOP
        ws_mp, ws_ot, ws_ave = get_dept_attendance(day_att, DEPT_WORKSHOP)

        # 2. BOILER/OFFICE/SWEEPER
        bo_mp, bo_ot, bo_ave = get_dept_attendance(day_att, DEPT_BOILER)

        # 3. MIXING
        mix_mp, mix_ot, mix_ave = get_dept_attendance(day_att, DEPT_MIXING)
        mix_entry = mixing_entries.get(cur_date)
        mix_actual = safe_float(mix_entry.compound_total) if mix_entry else 0.0
        mix_variation = safe_float(log.mixing_variation) if log else 0.0
        mix_final = round(mix_actual + mix_variation, 2)
        if mix_entry:
            mix_ct_kg = round(
                safe_float(mix_entry.compound_ct)
                + safe_float(mix_entry.compound_cc)
                + safe_float(mix_entry.compound_crt)
                + safe_float(mix_entry.compound_ncc)
                + safe_float(mix_entry.compound_nct)
                + safe_float(mix_entry.compound_nrt)
                + safe_float(mix_entry.compound_tar),
                2,
            )
            mix_at_kg = round(
                safe_float(mix_entry.compound_auto_tyre)
                + safe_float(mix_entry.compound_lcv_tyre)
                + safe_float(mix_entry.compound_auto_calender)
                + safe_float(mix_entry.compound_tractor),
                2,
            )
            mix_tb_kg = round(
                safe_float(mix_entry.compound_cycle_tube)
                + safe_float(mix_entry.compound_moulding_tube),
                2,
            )
        else:
            mix_ct_kg = 0.0
            mix_at_kg = 0.0
            mix_tb_kg = 0.0

        # 4. PATTI & DAGHA CALENDER
        cal_mp, cal_ot, cal_ave = get_dept_attendance(day_att, DEPT_CALENDER)
        cal_prod_kg = safe_float(log.calender_prod_kg) if log else 0.0
        cal_fab_scrap = safe_float(log.calender_fab_scrap) if log else 0.0
        cal_com_scrap = safe_float(log.calender_com_scrap) if log else 0.0

        # 5. CYCLE TYRE BUILDING
        # MP/OT: if separate or shares with CT Curing/Production
        ct_man = ct_manual_entries.get(cur_date)
        ct_bld_mp = 0
        ct_bld_ot = 0.0
        ct_bld_ave = 0.0
        ct_bld_prod_kg = safe_float(ct_man.parchi_kg) if ct_man else 0.0
        ct_bld_fab_scrap = safe_float(ct_man.calander_bias_cutt) if ct_man else 0.0

        # 6. CYCLE TYRE CURING/PRESS
        ct_cur_mp, ct_cur_ot, ct_cur_ave = get_dept_attendance(day_att, DEPT_CT_CURING)
        ct_cur_prod_num = ct_curing_by_date.get(cur_date, 0)
        ct_cur_pack_num = safe_int(ct_man.packing_pcs) if ct_man else 0
        ct_cur_theo_kg = round(ct_theo_by_date.get(cur_date, 0.0), 2)
        ct_cur_pack_kg = safe_float(ct_man.parchi_kg) if ct_man else 0.0
        ct_cur_variation = round(ct_cur_pack_kg - ct_cur_theo_kg, 2)
        ct_cur_rejection = ct_rejection_by_date.get(cur_date, 0)
        ct_cur_avg_prod = safe_div(ct_cur_prod_num, ct_cur_ave)
        ct_cur_avg_theo = safe_div(ct_cur_theo_kg, ct_cur_ave)
        ct_cur_avg_pack_kg = safe_div(ct_cur_pack_kg, ct_cur_ave)

        # 7. CYCLE TYRE PACKING
        ct_pck_mp, ct_pck_ot, ct_pck_ave = get_dept_attendance(day_att, DEPT_CT_PACKING)
        ct_pck_prod_num = ct_cur_pack_num
        ct_pck_prod_kg = ct_cur_pack_kg
        ct_pck_avg_prod = safe_div(ct_pck_prod_num, ct_pck_ave)
        ct_pck_avg_kg = safe_div(ct_pck_prod_kg, ct_pck_ave)

        # 8. AUTO TYRE BUILDING & BEAD
        at_bld_mp, at_bld_ot, at_bld_ave = get_dept_attendance(day_att, DEPT_AUTO_BUILDING)
        at_bld_prod_num = safe_int(log.auto_building_prod_num) if log else 0
        at_bld_fab_scrap = safe_float(log.auto_building_fab_scrap) if log else 0.0

        # 9. AUTO TYRE CURING & PACKING
        at_cur_mp, at_cur_ot, at_cur_ave = get_dept_attendance(day_att, DEPT_AUTO_CURING)
        at_man = at_manual_entries.get(cur_date)
        at_cur_prod_num = at_curing_by_date.get(cur_date, 0)
        at_cur_pack_num = at_cur_prod_num  # production IS packing for Auto
        at_cur_theo_kg = round(at_theo_by_date.get(cur_date, 0.0), 2)
        at_cur_pack_kg = safe_float(at_man.parchi_kg) if at_man else 0.0
        at_cur_variation = round(at_cur_pack_kg - at_cur_theo_kg, 2)
        at_cur_rejection = at_rejection_by_date.get(cur_date, 0)
        at_cur_avg_prod = safe_div(at_cur_prod_num, at_cur_ave)
        at_cur_avg_theo = safe_div(at_cur_theo_kg, at_cur_ave)
        at_cur_avg_pack_kg = safe_div(at_cur_pack_kg, at_cur_ave)

        # 10. CYCLE TUBE CURING
        tb_cur_mp, tb_cur_ot, tb_cur_ave = get_dept_attendance(day_att, DEPT_TUBE_CURING)
        tb_man = tube_manual_entries.get(cur_date)
        tb_cur_prod_num = tube_prod_by_date.get(cur_date, 0)
        tb_cur_first_grade = tube_first_by_date.get(cur_date, 0)
        tb_cur_second_grade = tube_second_by_date.get(cur_date, 0)
        tb_cur_third_grade = tube_third_by_date.get(cur_date, 0)
        tb_cur_first_grade_pct = safe_div(tb_cur_first_grade * 100, tb_cur_prod_num)
        tb_cur_wastage = safe_float(tb_man.total_tube_waste) if tb_man else 0.0
        tb_cur_avg_prod = safe_div(tb_cur_prod_num, tb_cur_ave)

        # 11. CYCLE TUBE PACKING
        tb_pck_mp, tb_pck_ot, tb_pck_ave = get_dept_attendance(day_att, DEPT_TUBE_PACKING)
        tb_pck_cur_prod = tb_cur_prod_num
        tb_pck_pack_prod = tb_cur_prod_num
        tb_pck_pack_kg = safe_float(tb_man.actual_wt_gross) if tb_man else 0.0
        tb_pck_avg_prod = safe_div(tb_pck_pack_prod, tb_pck_ave)
        tb_pck_avg_kg = safe_div(tb_pck_pack_kg, tb_pck_ave)

        # 12. PLANT TOTALS, 1ST GRADE %, WEIGHT & WASTAGE
        ct_cur_first_grade = ct_first_by_date.get(cur_date, 0)
        ct_cur_first_grade_pct = safe_div(ct_cur_first_grade * 100, ct_cur_prod_num)
        at_cur_first_grade = at_first_by_date.get(cur_date, 0)
        at_cur_first_grade_pct = safe_div(at_cur_first_grade * 100, at_cur_prod_num)
        factory_tyre_curing = ct_cur_prod_num + at_cur_prod_num
        factory_tyre_first_grade = ct_cur_first_grade + at_cur_first_grade
        factory_tyre_first_grade_pct = safe_div(factory_tyre_first_grade * 100, factory_tyre_curing)
        factory_total_curing = ct_cur_prod_num + at_cur_prod_num + tb_cur_prod_num
        factory_first_grade = ct_cur_first_grade + at_cur_first_grade + tb_cur_first_grade
        factory_first_grade_pct = safe_div(factory_first_grade * 100, factory_total_curing)

        ct_cur_theo_comp = round(ct_cur_theo_kg * 0.825, 2)
        at_cur_theo_comp = round(at_cur_theo_kg * 0.877, 2)
        tb_theo_wt = round(tube_theo_by_date.get(cur_date, 0.0), 2)
        tb_theo_comp = round(max(0.0, tb_theo_wt - (tb_cur_prod_num * 0.015)), 2) if tb_cur_prod_num > 0 else 0.0
        factory_theo_comp = round(ct_cur_theo_comp + at_cur_theo_comp + tb_theo_comp, 2)

        factory_wt_actual = round(ct_cur_pack_kg + at_cur_pack_kg + tb_pck_pack_kg, 2)
        factory_wt_theo = round(ct_cur_theo_kg + at_cur_theo_kg + tb_theo_wt, 2)

        ct_wastage_kg = round(
            (safe_float(ct_man.chakka) + safe_float(ct_man.calander_bias_cutt) + safe_float(ct_man.packing_wastage) + safe_float(ct_man.tar))
            if ct_man else 0.0,
            2,
        )
        at_wastage_kg = round(safe_float(at_man.wastage) if at_man else 0.0, 2)
        tb_wastage_kg = tb_cur_wastage
        factory_wastage_kg = round(ct_wastage_kg + at_wastage_kg + tb_wastage_kg, 2)
        factory_wastage_pct = safe_div(factory_wastage_kg * 100, mix_actual)

        total_mp = (
            ws_mp + bo_mp + mix_mp + cal_mp + ct_bld_mp + ct_cur_mp +
            ct_pck_mp + at_bld_mp + at_cur_mp + tb_cur_mp + tb_pck_mp
        )
        total_ot = round(
            ws_ot + bo_ot + mix_ot + cal_ot + ct_bld_ot + ct_cur_ot +
            ct_pck_ot + at_bld_ot + at_cur_ot + tb_cur_ot + tb_pck_ot, 2
        )
        total_ave = round(
            ws_ave + bo_ave + mix_ave + cal_ave + ct_bld_ave + ct_cur_ave +
            ct_pck_ave + at_bld_ave + at_cur_ave + tb_cur_ave + tb_pck_ave, 2
        )

        row = {
            "date": cur_date_str,
            "day": cur_date.strftime("%a"),
            "day_num": day,
            # WORK SHOP
            "ws_mp": ws_mp, "ws_ot": ws_ot, "ws_ave": ws_ave,
            # BOILER
            "bo_mp": bo_mp, "bo_ot": bo_ot, "bo_ave": bo_ave,
            # MIXING
            "mix_mp": mix_mp, "mix_ot": mix_ot, "mix_ave": mix_ave,
            "mix_actual": mix_actual, "mix_final": mix_final, "mix_variation": mix_variation,
            "mix_ct_kg": mix_ct_kg, "mix_at_kg": mix_at_kg, "mix_tb_kg": mix_tb_kg,
            # CALENDER
            "cal_mp": cal_mp, "cal_ot": cal_ot, "cal_ave": cal_ave,
            "cal_prod_kg": cal_prod_kg, "cal_fab_scrap": cal_fab_scrap, "cal_com_scrap": cal_com_scrap,
            # CT BUILDING
            "ct_bld_mp": ct_bld_mp, "ct_bld_ot": ct_bld_ot, "ct_bld_ave": ct_bld_ave,
            "ct_bld_prod_kg": ct_bld_prod_kg, "ct_bld_fab_scrap": ct_bld_fab_scrap,
            # CT CURING
            "ct_cur_mp": ct_cur_mp, "ct_cur_ot": ct_cur_ot, "ct_cur_ave": ct_cur_ave,
            "ct_cur_prod_num": ct_cur_prod_num, "ct_cur_pack_num": ct_cur_pack_num,
            "ct_cur_first_grade": ct_cur_first_grade, "ct_cur_first_grade_pct": ct_cur_first_grade_pct,
            "ct_cur_theo_kg": ct_cur_theo_kg, "ct_cur_pack_kg": ct_cur_pack_kg,
            "ct_cur_theo_comp": ct_cur_theo_comp,
            "ct_cur_variation": ct_cur_variation, "ct_cur_rejection": ct_cur_rejection,
            "ct_wastage_kg": ct_wastage_kg,
            "ct_cur_avg_prod": ct_cur_avg_prod, "ct_cur_avg_theo": ct_cur_avg_theo,
            "ct_cur_avg_pack_kg": ct_cur_avg_pack_kg,
            # CT PACKING
            "ct_pck_mp": ct_pck_mp, "ct_pck_ot": ct_pck_ot, "ct_pck_ave": ct_pck_ave,
            "ct_pck_prod_num": ct_pck_prod_num, "ct_pck_prod_kg": ct_pck_prod_kg,
            "ct_pck_avg_prod": ct_pck_avg_prod, "ct_pck_avg_kg": ct_pck_avg_kg,
            # AT BUILDING
            "at_bld_mp": at_bld_mp, "at_bld_ot": at_bld_ot, "at_bld_ave": at_bld_ave,
            "at_bld_prod_num": at_bld_prod_num, "at_bld_fab_scrap": at_bld_fab_scrap,
            # AT CURING
            "at_cur_mp": at_cur_mp, "at_cur_ot": at_cur_ot, "at_cur_ave": at_cur_ave,
            "at_cur_prod_num": at_cur_prod_num, "at_cur_pack_num": at_cur_pack_num,
            "at_cur_first_grade": at_cur_first_grade, "at_cur_first_grade_pct": at_cur_first_grade_pct,
            "at_cur_theo_kg": at_cur_theo_kg, "at_cur_pack_kg": at_cur_pack_kg,
            "at_cur_theo_comp": at_cur_theo_comp,
            "at_cur_variation": at_cur_variation, "at_cur_rejection": at_cur_rejection,
            "at_wastage_kg": at_wastage_kg,
            "at_cur_avg_prod": at_cur_avg_prod, "at_cur_avg_theo": at_cur_avg_theo,
            "at_cur_avg_pack_kg": at_cur_avg_pack_kg,
            # TUBE CURING
            "tb_cur_mp": tb_cur_mp, "tb_cur_ot": tb_cur_ot, "tb_cur_ave": tb_cur_ave,
            "tb_cur_prod_num": tb_cur_prod_num,
            "tb_cur_first_grade": tb_cur_first_grade, "tb_cur_second_grade": tb_cur_second_grade,
            "tb_cur_third_grade": tb_cur_third_grade, "tb_cur_first_grade_pct": tb_cur_first_grade_pct,
            "tb_cur_wastage": tb_cur_wastage,
            "tb_theo_wt": tb_theo_wt, "tb_theo_comp": tb_theo_comp,
            "tb_cur_avg_prod": tb_cur_avg_prod,
            # TUBE PACKING
            "tb_pck_mp": tb_pck_mp, "tb_pck_ot": tb_pck_ot, "tb_pck_ave": tb_pck_ave,
            "tb_pck_cur_prod": tb_pck_cur_prod, "tb_pck_pack_prod": tb_pck_pack_prod,
            "tb_pck_pack_kg": tb_pck_pack_kg, "tb_pck_avg_prod": tb_pck_avg_prod,
            "tb_pck_avg_kg": tb_pck_avg_kg,
            # TOTALS
            "factory_tyre_curing": factory_tyre_curing,
            "factory_tyre_first_grade": factory_tyre_first_grade,
            "factory_tyre_first_grade_pct": factory_tyre_first_grade_pct,
            "factory_total_curing": factory_total_curing,
            "factory_first_grade": factory_first_grade,
            "factory_first_grade_pct": factory_first_grade_pct,
            "factory_theo_comp": factory_theo_comp,
            "factory_wt_actual": factory_wt_actual,
            "factory_wt_theo": factory_wt_theo,
            "factory_wastage_kg": factory_wastage_kg,
            "factory_wastage_pct": factory_wastage_pct,
            "total_mp": total_mp, "total_ot": total_ot, "total_ave": total_ave,
            "has_manual": bool(log),
        }
        rows.append(row)

    # Compute monthly totals & averages row
    summary_totals = {}
    sum_keys = [
        "ws_mp", "ws_ot", "ws_ave", "bo_mp", "bo_ot", "bo_ave",
        "mix_mp", "mix_ot", "mix_ave", "mix_actual", "mix_final", "mix_variation",
        "mix_ct_kg", "mix_at_kg", "mix_tb_kg",
        "cal_mp", "cal_ot", "cal_ave", "cal_prod_kg", "cal_fab_scrap", "cal_com_scrap",
        "ct_bld_mp", "ct_bld_ot", "ct_bld_ave", "ct_bld_prod_kg", "ct_bld_fab_scrap",
        "ct_cur_mp", "ct_cur_ot", "ct_cur_ave", "ct_cur_prod_num", "ct_cur_pack_num",
        "ct_cur_first_grade", "ct_cur_theo_kg", "ct_cur_pack_kg", "ct_cur_theo_comp",
        "ct_cur_variation", "ct_cur_rejection", "ct_wastage_kg",
        "ct_pck_mp", "ct_pck_ot", "ct_pck_ave", "ct_pck_prod_num", "ct_pck_prod_kg",
        "at_bld_mp", "at_bld_ot", "at_bld_ave", "at_bld_prod_num", "at_bld_fab_scrap",
        "at_cur_mp", "at_cur_ot", "at_cur_ave", "at_cur_prod_num", "at_cur_pack_num",
        "at_cur_first_grade", "at_cur_theo_kg", "at_cur_pack_kg", "at_cur_theo_comp",
        "at_cur_variation", "at_cur_rejection", "at_wastage_kg",
        "tb_cur_mp", "tb_cur_ot", "tb_cur_ave", "tb_cur_prod_num",
        "tb_cur_first_grade", "tb_cur_second_grade", "tb_cur_third_grade", "tb_cur_wastage",
        "tb_theo_wt", "tb_theo_comp",
        "tb_pck_mp", "tb_pck_ot", "tb_pck_ave", "tb_pck_cur_prod", "tb_pck_pack_prod",
        "tb_pck_pack_kg",
        "factory_tyre_curing", "factory_tyre_first_grade",
        "factory_total_curing", "factory_first_grade", "factory_theo_comp",
        "factory_wt_actual", "factory_wt_theo", "factory_wastage_kg",
        "total_mp", "total_ot", "total_ave",
    ]
    for k in sum_keys:
        summary_totals[k] = round(sum(r[k] for r in rows), 2)

    # Calculate overall averages & monthly percentages
    summary_totals["ct_cur_first_grade_pct"] = safe_div(summary_totals["ct_cur_first_grade"] * 100, summary_totals["ct_cur_prod_num"])
    summary_totals["at_cur_first_grade_pct"] = safe_div(summary_totals["at_cur_first_grade"] * 100, summary_totals["at_cur_prod_num"])
    summary_totals["tb_cur_first_grade_pct"] = safe_div(summary_totals["tb_cur_first_grade"] * 100, summary_totals["tb_cur_prod_num"])
    summary_totals["factory_tyre_first_grade_pct"] = safe_div(summary_totals["factory_tyre_first_grade"] * 100, summary_totals["factory_tyre_curing"])
    summary_totals["factory_first_grade_pct"] = safe_div(summary_totals["factory_first_grade"] * 100, summary_totals["factory_total_curing"])
    summary_totals["ct_wastage_pct"] = safe_div(summary_totals["ct_wastage_kg"] * 100, summary_totals["mix_ct_kg"])
    summary_totals["at_wastage_pct"] = safe_div(summary_totals["at_wastage_kg"] * 100, summary_totals["mix_at_kg"])
    summary_totals["tb_wastage_pct"] = safe_div(summary_totals["tb_cur_wastage"] * 100, summary_totals["mix_tb_kg"])
    summary_totals["factory_wastage_pct"] = safe_div(summary_totals["factory_wastage_kg"] * 100, summary_totals["mix_actual"])
    summary_totals["fab_cal_scrap_kg"] = round(
        summary_totals["cal_fab_scrap"] + summary_totals["cal_com_scrap"] + summary_totals["at_bld_fab_scrap"],
        2,
    )
    summary_totals["fab_cal_scrap_pct"] = safe_div(summary_totals["fab_cal_scrap_kg"] * 100, summary_totals["mix_actual"])
    summary_totals["factory_wt_diff"] = round(summary_totals["factory_wt_actual"] - summary_totals["factory_wt_theo"], 2)
    summary_totals["ct_cur_avg_prod"] = safe_div(summary_totals["ct_cur_prod_num"], summary_totals["ct_cur_ave"])
    summary_totals["ct_cur_avg_theo"] = safe_div(summary_totals["ct_cur_theo_kg"], summary_totals["ct_cur_ave"])
    summary_totals["ct_cur_avg_pack_kg"] = safe_div(summary_totals["ct_cur_pack_kg"], summary_totals["ct_cur_ave"])
    summary_totals["ct_pck_avg_prod"] = safe_div(summary_totals["ct_pck_prod_num"], summary_totals["ct_pck_ave"])
    summary_totals["ct_pck_avg_kg"] = safe_div(summary_totals["ct_pck_prod_kg"], summary_totals["ct_pck_ave"])
    summary_totals["at_cur_avg_prod"] = safe_div(summary_totals["at_cur_prod_num"], summary_totals["at_cur_ave"])
    summary_totals["at_cur_avg_theo"] = safe_div(summary_totals["at_cur_theo_kg"], summary_totals["at_cur_ave"])
    summary_totals["at_cur_avg_pack_kg"] = safe_div(summary_totals["at_cur_pack_kg"], summary_totals["at_cur_ave"])
    summary_totals["tb_cur_avg_prod"] = safe_div(summary_totals["tb_cur_prod_num"], summary_totals["tb_cur_ave"])
    summary_totals["tb_pck_avg_prod"] = safe_div(summary_totals["tb_pck_pack_prod"], summary_totals["tb_pck_ave"])
    summary_totals["tb_pck_avg_kg"] = safe_div(summary_totals["tb_pck_pack_kg"], summary_totals["tb_pck_ave"])

    return Response({
        "month": f"{year}-{month:02d}",
        "month_name": calendar.month_name[month],
        "year": year,
        "days_in_month": num_days,
        "rows": rows,
        "totals": summary_totals,
    })


@api_view(["POST"])
@permission_classes([AllowAny])
def save_daily_manual_log(request):
    """
    Saves or updates manual log fields for a date:
    - mixing_variation
    - calender_prod_kg
    - calender_fab_scrap
    - calender_com_scrap
    - auto_building_prod_num
    - auto_building_fab_scrap
    - notes
    """
    date_str = request.data.get("date")
    if not date_str:
        return Response({"error": "date is required"}, status=status.HTTP_400_BAD_REQUEST)

    log, _ = PlantPerformanceDailyLog.objects.get_or_create(date=date_str)

    if "mixing_variation" in request.data:
        log.mixing_variation = Decimal(str(request.data.get("mixing_variation") or 0))
    if "calender_prod_kg" in request.data:
        log.calender_prod_kg = Decimal(str(request.data.get("calender_prod_kg") or 0))
    if "calender_fab_scrap" in request.data:
        log.calender_fab_scrap = Decimal(str(request.data.get("calender_fab_scrap") or 0))
    if "calender_com_scrap" in request.data:
        log.calender_com_scrap = Decimal(str(request.data.get("calender_com_scrap") or 0))
    if "auto_building_prod_num" in request.data:
        log.auto_building_prod_num = int(request.data.get("auto_building_prod_num") or 0)
    if "auto_building_fab_scrap" in request.data:
        log.auto_building_fab_scrap = Decimal(str(request.data.get("auto_building_fab_scrap") or 0))
    if "notes" in request.data:
        log.notes = request.data.get("notes") or ""

    log.save()
    return Response(PlantPerformanceDailyLogSerializer(log).data)


@api_view(["GET"])
@permission_classes([AllowAny])
def monthly_summary_rollup(request):
    """
    Returns high-level department roll-up summary matching Sheet1 of the Excel workbook.
    """
    # Reuse daily_plant_performance to compute the monthly rollup
    res = daily_plant_performance(request._request)
    data = res.data
    totals = data.get("totals", {})

    departments = [
        {
            "name": "Mixing",
            "manpower_total": totals.get("mix_mp", 0),
            "ot_total": totals.get("mix_ot", 0),
            "ave_att": totals.get("mix_ave", 0),
            "prod_units": f"{totals.get('mix_final', 0):,.2f} Kg",
            "avg_per_manpower": safe_div(totals.get("mix_final", 0), totals.get("mix_ave", 0)),
        },
        {
            "name": "Patti & Dagha Calender",
            "manpower_total": totals.get("cal_mp", 0),
            "ot_total": totals.get("cal_ot", 0),
            "ave_att": totals.get("cal_ave", 0),
            "prod_units": f"{totals.get('cal_prod_kg', 0):,.2f} Kg",
            "avg_per_manpower": safe_div(totals.get("cal_prod_kg", 0), totals.get("cal_ave", 0)),
        },
        {
            "name": "Cycle Tyre Curing",
            "manpower_total": totals.get("ct_cur_mp", 0),
            "ot_total": totals.get("ct_cur_ot", 0),
            "ave_att": totals.get("ct_cur_ave", 0),
            "prod_units": f"{totals.get('ct_cur_prod_num', 0):,} Pcs",
            "avg_per_manpower": totals.get("ct_cur_avg_prod", 0),
        },
        {
            "name": "Cycle Tyre Packing",
            "manpower_total": totals.get("ct_pck_mp", 0),
            "ot_total": totals.get("ct_pck_ot", 0),
            "ave_att": totals.get("ct_pck_ave", 0),
            "prod_units": f"{totals.get('ct_pck_prod_num', 0):,} Pcs",
            "avg_per_manpower": totals.get("ct_pck_avg_prod", 0),
        },
        {
            "name": "Auto Tyre Building",
            "manpower_total": totals.get("at_bld_mp", 0),
            "ot_total": totals.get("at_bld_ot", 0),
            "ave_att": totals.get("at_bld_ave", 0),
            "prod_units": f"{totals.get('at_bld_prod_num', 0):,} Pcs",
            "avg_per_manpower": safe_div(totals.get("at_bld_prod_num", 0), totals.get("at_bld_ave", 0)),
        },
        {
            "name": "Auto Tyre Curing",
            "manpower_total": totals.get("at_cur_mp", 0),
            "ot_total": totals.get("at_cur_ot", 0),
            "ave_att": totals.get("at_cur_ave", 0),
            "prod_units": f"{totals.get('at_cur_prod_num', 0):,} Pcs",
            "avg_per_manpower": totals.get("at_cur_avg_prod", 0),
        },
        {
            "name": "Cycle Tube Curing",
            "manpower_total": totals.get("tb_cur_mp", 0),
            "ot_total": totals.get("tb_cur_ot", 0),
            "ave_att": totals.get("tb_cur_ave", 0),
            "prod_units": f"{totals.get('tb_cur_prod_num', 0):,} Pcs",
            "avg_per_manpower": totals.get("tb_cur_avg_prod", 0),
        },
        {
            "name": "Cycle Tube Packing",
            "manpower_total": totals.get("tb_pck_mp", 0),
            "ot_total": totals.get("tb_pck_ot", 0),
            "ave_att": totals.get("tb_pck_ave", 0),
            "prod_units": f"{totals.get('tb_pck_pack_prod', 0):,} Pcs",
            "avg_per_manpower": totals.get("tb_pck_avg_prod", 0),
        },
        {
            "name": "Work Shop",
            "manpower_total": totals.get("ws_mp", 0),
            "ot_total": totals.get("ws_ot", 0),
            "ave_att": totals.get("ws_ave", 0),
            "prod_units": "-",
            "avg_per_manpower": "-",
        },
        {
            "name": "Boiler / Office / Sweeper",
            "manpower_total": totals.get("bo_mp", 0),
            "ot_total": totals.get("bo_ot", 0),
            "ave_att": totals.get("bo_ave", 0),
            "prod_units": "-",
            "avg_per_manpower": "-",
        },
    ]

    return Response({
        "month": data.get("month"),
        "month_name": data.get("month_name"),
        "year": data.get("year"),
        "total_manpower": totals.get("total_mp", 0),
        "total_ot": totals.get("total_ot", 0),
        "total_ave_att": totals.get("total_ave", 0),
        "departments": departments,
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def plant_advanced_analytics(request):
    """
    Advanced Factory Intelligence & Predictive Analytics Endpoint.
    Grounded strictly in RDS MySQL models: Mixing, Cycle Tyre, Auto Tyre, Cycle Tube, and HRMS.
    """
    month_str = request.query_params.get("month")
    today = datetime.date.today()

    if month_str:
        try:
            year, month = map(int, month_str.split("-"))
        except ValueError:
            year, month = today.year, today.month
    else:
        year, month = today.year, today.month

    # Previous month string
    if month == 1:
        prev_year, prev_month = year - 1, 12
    else:
        prev_year, prev_month = year, month - 1
    prev_month_str = f"{prev_year}-{prev_month:02d}"

    # Query current month and previous month
    cur_res = daily_plant_performance(request._request).data
    
    # Fake request for previous month
    from rest_framework.test import APIRequestFactory
    req_prev = APIRequestFactory().get(f"/api/plant-performance/daily/?month={prev_month_str}")
    req_prev.user = request.user
    prev_res = daily_plant_performance(req_prev).data

    c_tot = cur_res.get("totals", {})
    p_tot = prev_res.get("totals", {})
    rows = cur_res.get("rows", [])

    # 1. Month-on-Month Comparison
    def mom_delta(curr_val, prev_val, round_digits=1):
        c = float(curr_val or 0)
        p = float(prev_val or 0)
        diff = c - p
        pct = (diff / p * 100) if p != 0 else (100.0 if c > 0 else 0.0)
        return {
            "current": round(c, round_digits),
            "previous": round(p, round_digits),
            "diff": round(diff, round_digits),
            "pct": round(pct, 1),
            "direction": "up" if diff > 0 else ("down" if diff < 0 else "neutral"),
        }

    mom = {
        "cycle_tyre_curing": mom_delta(c_tot.get("ct_cur_prod_num"), p_tot.get("ct_cur_prod_num"), 0),
        "auto_tyre_curing": mom_delta(c_tot.get("at_cur_prod_num"), p_tot.get("at_cur_prod_num"), 0),
        "tube_curing": mom_delta(c_tot.get("tb_cur_prod_num"), p_tot.get("tb_cur_prod_num"), 0),
        "mixing_output_kg": mom_delta(c_tot.get("mix_final"), p_tot.get("mix_final"), 2),
        "factory_wt_actual_kg": mom_delta(c_tot.get("factory_wt_actual"), p_tot.get("factory_wt_actual"), 2),
        "factory_wastage_pct": mom_delta(c_tot.get("factory_wastage_pct"), p_tot.get("factory_wastage_pct"), 2),
        "total_manpower": mom_delta(c_tot.get("total_mp"), p_tot.get("total_mp"), 0),
        "total_overtime_hrs": mom_delta(c_tot.get("total_ot"), p_tot.get("total_ot"), 1),
        "calender_prod_kg": mom_delta(c_tot.get("cal_prod_kg"), p_tot.get("cal_prod_kg"), 2),
    }

    # 2. Plant Intelligence Summaries
    ct_curing = c_tot.get("ct_cur_prod_num", 0) or 0
    ct_packed = c_tot.get("ct_pck_prod_num", 0) or 0
    ct_first_grade = c_tot.get("ct_cur_first_grade", 0) or 0
    ct_first_grade_pct = c_tot.get("ct_cur_first_grade_pct", 0) or 0
    ct_rejection = c_tot.get("ct_cur_rejection", 0) or 0
    ct_rej_rate = safe_div(ct_rejection * 100, ct_curing)
    ct_packing_efficiency = safe_div(ct_packed * 100, ct_curing)
    ct_wt_actual = c_tot.get("ct_cur_pack_kg", 0) or 0
    ct_wt_theo = c_tot.get("ct_cur_theo_kg", 0) or 0
    ct_comp_actual = c_tot.get("mix_ct_kg", 0) or 0
    ct_comp_theo = c_tot.get("ct_cur_theo_comp", 0) or 0
    ct_wastage_kg = c_tot.get("ct_wastage_kg", 0) or 0
    ct_wastage_pct = c_tot.get("ct_wastage_pct", 0) or 0

    at_curing = c_tot.get("at_cur_prod_num", 0) or 0
    at_building = c_tot.get("at_bld_prod_num", 0) or 0
    at_first_grade = c_tot.get("at_cur_first_grade", 0) or 0
    at_first_grade_pct = c_tot.get("at_cur_first_grade_pct", 0) or 0
    at_rejection = c_tot.get("at_cur_rejection", 0) or 0
    at_rej_rate = safe_div(at_rejection * 100, at_curing)
    at_build_cure_gap = at_curing - at_building
    at_wt_actual = c_tot.get("at_cur_pack_kg", 0) or 0
    at_wt_theo = c_tot.get("at_cur_theo_kg", 0) or 0
    at_comp_actual = c_tot.get("mix_at_kg", 0) or 0
    at_comp_theo = c_tot.get("at_cur_theo_comp", 0) or 0
    at_wastage_kg = c_tot.get("at_wastage_kg", 0) or 0
    at_wastage_pct = c_tot.get("at_wastage_pct", 0) or 0

    tube_curing = c_tot.get("tb_cur_prod_num", 0) or 0
    tb_first_grade = c_tot.get("tb_cur_first_grade", 0) or 0
    tb_second_grade = c_tot.get("tb_cur_second_grade", 0) or 0
    tb_third_grade = c_tot.get("tb_cur_third_grade", 0) or 0
    tb_first_grade_pct = c_tot.get("tb_cur_first_grade_pct", 0) or 0
    tube_packed = c_tot.get("tb_pck_pack_prod", 0) or 0
    tube_scrap = c_tot.get("tb_cur_wastage", 0) or 0
    tube_packing_efficiency = safe_div(tube_packed * 100, tube_curing)
    tb_wt_actual = c_tot.get("tb_pck_pack_kg", 0) or 0
    tb_wt_theo = c_tot.get("tb_theo_wt", 0) or 0
    tb_comp_actual = c_tot.get("mix_tb_kg", 0) or 0
    tb_comp_theo = c_tot.get("tb_theo_comp", 0) or 0
    tb_wastage_pct = c_tot.get("tb_wastage_pct", 0) or 0

    mix_final = c_tot.get("mix_final", 0) or 0
    mix_actual = c_tot.get("mix_actual", 0) or 0
    mix_variation = c_tot.get("mix_variation", 0) or 0
    cal_fab_scrap = c_tot.get("cal_fab_scrap", 0) or 0
    cal_com_scrap = c_tot.get("cal_com_scrap", 0) or 0
    at_fab_scrap = c_tot.get("at_bld_fab_scrap", 0) or 0

    factory_wastage_kg = c_tot.get("factory_wastage_kg", 0) or 0
    factory_wastage_pct = c_tot.get("factory_wastage_pct", 0) or 0
    fab_cal_scrap_kg = c_tot.get("fab_cal_scrap_kg", 0) or 0
    fab_cal_scrap_pct = c_tot.get("fab_cal_scrap_pct", 0) or 0
    total_scrap_kg = round(factory_wastage_kg + fab_cal_scrap_kg, 2)

    total_theo_compound = c_tot.get("factory_theo_comp", 0) or round(ct_comp_theo + at_comp_theo + tb_comp_theo, 2)
    compound_buffer_kg = round(mix_final - total_theo_compound, 2)

    factory_wt_actual = c_tot.get("factory_wt_actual", 0) or 0
    factory_wt_theo = c_tot.get("factory_wt_theo", 0) or 0
    factory_wt_diff = c_tot.get("factory_wt_diff", 0) or 0

    factory_totals = {
        "total_curing_units": ct_curing + at_curing + tube_curing,
        "total_first_grade_units": c_tot.get("factory_first_grade", 0) or 0,
        "first_grade_pct": c_tot.get("factory_first_grade_pct", 0) or 0,
        "total_curing_tyres": ct_curing + at_curing,
        "total_first_grade_tyres": c_tot.get("factory_tyre_first_grade", 0) or 0,
        "tyre_first_grade_pct": c_tot.get("factory_tyre_first_grade_pct", 0) or 0,
        "total_compound_actual_kg": mix_actual,
        "total_compound_final_kg": mix_final,
        "total_compound_theo_kg": total_theo_compound,
        "compound_variance_kg": compound_buffer_kg,
        "total_weight_actual_kg": factory_wt_actual,
        "total_weight_theo_kg": factory_wt_theo,
        "weight_diff_kg": factory_wt_diff,
        "process_wastage_kg": factory_wastage_kg,
        "process_wastage_pct": factory_wastage_pct,
        "fabric_cal_scrap_kg": fab_cal_scrap_kg,
        "fabric_cal_scrap_pct": fab_cal_scrap_pct,
        "all_in_scrap_kg": total_scrap_kg,
        "all_in_scrap_pct": safe_div(total_scrap_kg * 100, mix_actual),
    }

    division_summary = [
        {
            "key": "cycle_tyre",
            "name": "Cycle Tyre",
            "curing_pcs": ct_curing,
            "first_grade_pcs": ct_first_grade,
            "first_grade_pct": ct_first_grade_pct,
            "weight_actual_kg": ct_wt_actual,
            "weight_theo_kg": ct_wt_theo,
            "weight_diff_kg": round(ct_wt_actual - ct_wt_theo, 2),
            "compound_actual_kg": ct_comp_actual,
            "compound_theo_kg": ct_comp_theo,
            "compound_variance_kg": round(ct_comp_actual - ct_comp_theo, 2),
            "wastage_kg": ct_wastage_kg,
            "wastage_pct": ct_wastage_pct,
        },
        {
            "key": "auto_tyre",
            "name": "Auto Tyre",
            "curing_pcs": at_curing,
            "first_grade_pcs": at_first_grade,
            "first_grade_pct": at_first_grade_pct,
            "weight_actual_kg": at_wt_actual,
            "weight_theo_kg": at_wt_theo,
            "weight_diff_kg": round(at_wt_actual - at_wt_theo, 2),
            "compound_actual_kg": at_comp_actual,
            "compound_theo_kg": at_comp_theo,
            "compound_variance_kg": round(at_comp_actual - at_comp_theo, 2),
            "wastage_kg": at_wastage_kg,
            "wastage_pct": at_wastage_pct,
            "fabric_scrap_kg": at_fab_scrap,
        },
        {
            "key": "cycle_tube",
            "name": "Cycle Tube",
            "curing_pcs": tube_curing,
            "first_grade_pcs": tb_first_grade,
            "second_grade_pcs": tb_second_grade,
            "third_grade_pcs": tb_third_grade,
            "first_grade_pct": tb_first_grade_pct,
            "weight_actual_kg": tb_wt_actual,
            "weight_theo_kg": tb_wt_theo,
            "weight_diff_kg": round(tb_wt_actual - tb_wt_theo, 2),
            "compound_actual_kg": tb_comp_actual,
            "compound_theo_kg": tb_comp_theo,
            "compound_variance_kg": round(tb_comp_actual - tb_comp_theo, 2),
            "wastage_kg": tube_scrap,
            "wastage_pct": tb_wastage_pct,
        },
    ]

    plant_summaries = {
        "cycle_tyre": {
            "curing_total": ct_curing,
            "first_grade_total": ct_first_grade,
            "first_grade_pct": ct_first_grade_pct,
            "packing_total": ct_packed,
            "rejection_total": ct_rejection,
            "rejection_rate_pct": ct_rej_rate,
            "packing_efficiency_pct": ct_packing_efficiency,
            "wip_accumulation": max(0, ct_curing - ct_packed),
            "weight_actual_kg": ct_wt_actual,
            "weight_theo_kg": ct_wt_theo,
            "compound_actual_kg": ct_comp_actual,
            "compound_theo_kg": ct_comp_theo,
            "wastage_kg": ct_wastage_kg,
            "wastage_pct": ct_wastage_pct,
            "avg_output_per_worker": c_tot.get("ct_cur_avg_prod", 0),
        },
        "auto_tyre": {
            "curing_total": at_curing,
            "first_grade_total": at_first_grade,
            "first_grade_pct": at_first_grade_pct,
            "building_total": at_building,
            "rejection_total": at_rejection,
            "rejection_rate_pct": at_rej_rate,
            "building_curing_gap": at_build_cure_gap,
            "weight_actual_kg": at_wt_actual,
            "weight_theo_kg": at_wt_theo,
            "compound_actual_kg": at_comp_actual,
            "compound_theo_kg": at_comp_theo,
            "wastage_kg": at_wastage_kg,
            "wastage_pct": at_wastage_pct,
            "avg_output_per_worker": c_tot.get("at_cur_avg_prod", 0),
        },
        "cycle_tube": {
            "curing_total": tube_curing,
            "first_grade_total": tb_first_grade,
            "second_grade_total": tb_second_grade,
            "third_grade_total": tb_third_grade,
            "first_grade_pct": tb_first_grade_pct,
            "packing_total": tube_packed,
            "scrap_total_kg": tube_scrap,
            "wastage_pct": tb_wastage_pct,
            "weight_actual_kg": tb_wt_actual,
            "weight_theo_kg": tb_wt_theo,
            "compound_actual_kg": tb_comp_actual,
            "compound_theo_kg": tb_comp_theo,
            "packing_efficiency_pct": tube_packing_efficiency,
            "avg_output_per_worker": c_tot.get("tb_cur_avg_prod", 0),
        },
        "mixing": {
            "final_compound_kg": mix_final,
            "actual_mixed_kg": mix_actual,
            "mixing_variation_kg": mix_variation,
            "process_wastage_kg": factory_wastage_kg,
            "process_wastage_pct": factory_wastage_pct,
            "fabric_cal_scrap_kg": fab_cal_scrap_kg,
            "fabric_cal_scrap_pct": fab_cal_scrap_pct,
            "total_scrap_kg": total_scrap_kg,
            "theoretical_demand_kg": total_theo_compound,
            "buffer_generated_kg": compound_buffer_kg,
            "scrap_rate_pct": factory_wastage_pct,
        },
    }

    # 3. Daily Trends (Time Series)
    daily_trends = []
    total_tyres_list = []

    for r in rows:
        d_str = r.get("date")
        ct_c = r.get("ct_cur_prod_num", 0) or 0
        at_c = r.get("at_cur_prod_num", 0) or 0
        tb_c = r.get("tb_cur_prod_num", 0) or 0
        m_kg = r.get("mix_final", 0) or 0
        tot_tyres = ct_c + at_c
        total_tyres_list.append(tot_tyres)

        daily_trends.append({
            "date": d_str,
            "day": r.get("day"),
            "cycle_tyre": ct_c,
            "ct_first_grade": r.get("ct_cur_first_grade", 0) or 0,
            "ct_first_grade_pct": r.get("ct_cur_first_grade_pct", 0) or 0,
            "auto_tyre": at_c,
            "at_first_grade": r.get("at_cur_first_grade", 0) or 0,
            "at_first_grade_pct": r.get("at_cur_first_grade_pct", 0) or 0,
            "factory_first_grade": r.get("factory_first_grade", 0) or 0,
            "factory_first_grade_pct": r.get("factory_first_grade_pct", 0) or 0,
            "tube": tb_c,
            "tb_first_grade": r.get("tb_cur_first_grade", 0) or 0,
            "tb_second_grade": r.get("tb_cur_second_grade", 0) or 0,
            "tb_third_grade": r.get("tb_cur_third_grade", 0) or 0,
            "tb_first_grade_pct": r.get("tb_cur_first_grade_pct", 0) or 0,
            "total_units": r.get("factory_total_curing", 0) or 0,
            "mixing_kg": m_kg,
            "mix_ct_kg": r.get("mix_ct_kg", 0) or 0,
            "mix_at_kg": r.get("mix_at_kg", 0) or 0,
            "mix_tb_kg": r.get("mix_tb_kg", 0) or 0,
            "factory_wt_actual": r.get("factory_wt_actual", 0) or 0,
            "factory_wt_theo": r.get("factory_wt_theo", 0) or 0,
            "factory_wastage_kg": r.get("factory_wastage_kg", 0) or 0,
            "factory_wastage_pct": r.get("factory_wastage_pct", 0) or 0,
            "total_tyres": tot_tyres,
            "manpower": r.get("total_mp", 0),
            "ot_hours": r.get("total_ot", 0),
        })

    # 7-day rolling average
    rolling_7d = []
    for i in range(len(total_tyres_list)):
        start_idx = max(0, i - 6)
        window = total_tyres_list[start_idx : i + 1]
        rolling_7d.append(round(sum(window) / len(window), 1) if window else 0)

    for idx, dt in enumerate(daily_trends):
        dt["rolling_7d_avg"] = rolling_7d[idx]

    # 4. Statistical Anomalies
    anomalies = []
    active_ct = [x["cycle_tyre"] for x in daily_trends if x["cycle_tyre"] > 0]
    if len(active_ct) > 2:
        mean_ct = statistics.mean(active_ct)
        std_ct = statistics.stdev(active_ct)
        for r in rows:
            val = r.get("ct_cur_prod_num", 0) or 0
            if val > 0 and (val < mean_ct - 2 * std_ct or val > mean_ct + 2 * std_ct):
                anomalies.append({
                    "date": r.get("date"),
                    "type": "statistical_outlier",
                    "severity": "high" if val < mean_ct - 2 * std_ct else "info",
                    "title": f"Cycle Tyre Curing Output Deviation ({val:,} pcs)",
                    "detail": f"Output on {r.get('date')} differed by {val - mean_ct:+.0f} pcs from month mean ({mean_ct:.0f} ± {std_ct:.0f}).",
                })

    for r in rows:
        ot = r.get("total_ot", 0) or 0
        tot_tyres = (r.get("ct_cur_prod_num", 0) or 0) + (r.get("at_cur_prod_num", 0) or 0)
        if ot > 50 and tot_tyres == 0:
            anomalies.append({
                "date": r.get("date"),
                "type": "operational_disconnect",
                "severity": "warning",
                "title": f"High Overtime with Zero Production on {r.get('date')}",
                "detail": f"{ot} OT hours logged while tyre production was 0 pcs (Possible maintenance or setup shift).",
            })

    daily_scraps = []
    for r in rows:
        sc = (r.get("cal_fab_scrap", 0) or 0) + (r.get("cal_com_scrap", 0) or 0) + (r.get("at_bld_fab_scrap", 0) or 0)
        if sc > 0:
            daily_scraps.append((r.get("date"), sc))
    if daily_scraps:
        sc_vals = [s[1] for s in daily_scraps]
        avg_sc = statistics.mean(sc_vals)
        for d_str, sc in daily_scraps:
            if sc > avg_sc * 1.8 and sc > 50:
                anomalies.append({
                    "date": d_str,
                    "type": "scrap_spike",
                    "severity": "warning",
                    "title": f"Fabric/Compound Scrap Spike ({sc:.1f} kg)",
                    "detail": f"Scrap was {sc - avg_sc:+.1f} kg above daily average ({avg_sc:.1f} kg).",
                })

    # 5. Bottlenecks
    bottlenecks = []
    if ct_curing > 0 and ct_packed > 0:
        wip = ct_curing - ct_packed
        if wip > 5000:
            bottlenecks.append({
                "area": "Cycle Tyre Packing Floor",
                "severity": "medium",
                "title": f"Cycle Tyre WIP Accumulation ({wip:,} pcs)",
                "observation": f"Total cured tyres ({ct_curing:,}) exceeded packed tyres ({ct_packed:,}). Unpacked tyres sitting on floor.",
                "action": "Align packing department shift hours or manpower with curing press velocity.",
            })

    if at_curing > 0 and at_building > 0:
        gap = at_curing - at_building
        if abs(gap) > 1000:
            bottlenecks.append({
                "area": "Auto Tyre Building vs Curing Press",
                "severity": "high" if gap > 0 else "medium",
                "title": f"Auto Tyre Building/Curing Imbalance ({abs(gap):,} pcs)",
                "observation": f"Curing ({at_curing:,} pcs) vs Building ({at_building:,} pcs) mismatch by {gap:+,} pcs.",
                "action": "Audit green tyre buffer stock between building and curing stages.",
            })

    if compound_buffer_kg < -2000:
        bottlenecks.append({
            "area": "Banbury / Mixing Mill Capacity",
            "severity": "high",
            "title": f"Theoretical Compound Deficit ({abs(compound_buffer_kg):,.0f} kg)",
            "observation": f"Theoretical curing demand ({total_theo_compound:,.0f} kg) exceeded mixing output ({mix_final:,.0f} kg).",
            "action": "Increase masterbatch mixing batches to avoid curing press starvation.",
        })

    # 6. Management Recommendations
    recommendations = []
    ct_growth = mom["cycle_tyre_curing"]["pct"]
    at_growth = mom["auto_tyre_curing"]["pct"]
    recommendations.append({
        "category": "Volume & Throughput Momentum",
        "badge": "Positive Momentum" if ct_growth >= 0 else "Decline Alert",
        "badge_color": "emerald" if ct_growth >= 0 else "rose",
        "headline": f"Tyre Output expanded: Cycle Tyre {ct_growth:+.1f}%, Auto Tyre {at_growth:+.1f}% MoM.",
        "text": f"Plant achieved total tyre curing of {ct_curing + at_curing:,} pcs in {cur_res.get('month_name')} {year} compared to {p_tot.get('ct_cur_prod_num', 0) + p_tot.get('at_cur_prod_num', 0):,} pcs in {prev_month_str}.",
    })

    if factory_wastage_kg > 0 or fab_cal_scrap_kg > 0:
        recommendations.append({
            "category": "Material Yield & Scrap Minimization",
            "badge": "Scrap Audit",
            "badge_color": "amber",
            "headline": f"Factory Process Wastage is {factory_wastage_pct:.2f}% ({factory_wastage_kg:,.1f} kg of {mix_actual:,.0f} kg mixed).",
            "text": f"Division breakdown: Cycle Tyre {ct_wastage_kg:,.1f} kg ({ct_wastage_pct:.2f}%), Auto Tyre {at_wastage_kg:,.1f} kg ({at_wastage_pct:.2f}%), Cycle Tube {tube_scrap:,.1f} kg ({tb_wastage_pct:.2f}%). Separate Fabric/Calender Scrap: {fab_cal_scrap_kg:,.1f} kg ({fab_cal_scrap_pct:.2f}%).",
        })

    tot_ot = c_tot.get("total_ot", 0) or 0
    tot_mp = c_tot.get("total_mp", 0) or 0
    if tot_mp > 0:
        ot_per_worker = round(tot_ot / tot_mp, 1)
        recommendations.append({
            "category": "Workforce & Overtime Rationalization",
            "badge": "Manpower Efficiency",
            "badge_color": "blue",
            "headline": f"Plant Overtime averaged {ot_per_worker} hours per logged attendee.",
            "text": f"Total overtime hours reached {tot_ot:,.1f} hrs across {cur_res.get('month_name')}. Ensure overtime shifts correlate directly with high-volume curing runs.",
        })

    return Response({
        "status": "success",
        "month": f"{year}-{month:02d}",
        "month_name": cur_res.get("month_name"),
        "year": year,
        "prev_month": prev_month_str,
        "mom_comparison": mom,
        "division_summary": division_summary,
        "factory_totals": factory_totals,
        "plant_summaries": plant_summaries,
        "daily_trends": daily_trends,
        "anomalies": anomalies,
        "bottlenecks": bottlenecks,
        "recommendations": recommendations,
    })


from .intelligence_service import get_factory_intelligence_data

@api_view(["GET"])
@permission_classes([AllowAny])
def factory_intelligence_api(request):
    """
    Complete Factory Intelligence Endpoint across all 8 Workspaces.
    Strictly read-only via analytics_readonly connection with field-level RBAC.
    Returns data shaped for frontend: {status, data: {workspaces: {...}}}
    """
    month_str = request.query_params.get("month")
    raw = get_factory_intelligence_data(month_str=month_str, user=request.user)

    if raw.get("status") != "success":
        return Response({"status": "error", "error": raw.get("error", "Unknown error")}, status=500)

    ws01 = raw.get("workspace_01_factory_command", {})
    ws02 = raw.get("workspace_02_division_benchmarks", {})
    ws03 = raw.get("workspace_03_production_product_mix", {})
    ws04 = raw.get("workspace_04_manpower_overtime", {})
    ws05 = raw.get("workspace_05_compound_raw_materials", {})
    ws06 = raw.get("workspace_06_curing_packing_flow", {})
    ws07 = raw.get("workspace_07_commercial_invoicing", {})
    ws08 = raw.get("workspace_08_management_directives", {})

    ft = ws01.get("factory_totals", {})
    spc = ws01.get("preliminary_2sigma_screening", {})
    daily_raw = ws01.get("trajectory_series", [])

    daily_series = []
    for row in daily_raw:
        daily_series.append({
            "day": row.get("day_num", row.get("day")),
            "date": str(row.get("date", "")),
            "tyres": row.get("total_tyres", row.get("output", row.get("tyres", 0))),
            "is_operating": row.get("is_operating_day", row.get("is_operating", True)),
            "z_score": row.get("z_score"),
            "anomaly_level": row.get("anomaly_level", "NORMAL"),
        })

    # Quality
    quality_grading = ws03.get("quality_grading", {})
    top_skus_raw = ws03.get("top_cycle_tyre_skus", [])
    top_skus = []
    for sku in top_skus_raw:
        top_skus.append({
            "item_name": (sku.get("tyre_item__sku") or sku.get("tyre_item__size") or "Unknown SKU"),
            "cured_qty": sku.get("cured_pcs", 0),
        })

    # Divisions
    raw_divs = ws02.get("divisions", [])
    divisions = []
    for dv in raw_divs:
        is_mixing = dv.get("id") == "mixing_mill"
        divisions.append({
            "division": dv.get("name", ""),
            "cured_volume": dv.get("gross_output_kg") if is_mixing else dv.get("gross_output_pcs"),
            "packed_volume": None if is_mixing else dv.get("packed_pcs"),
            "unit": "kg" if is_mixing else "pcs",
            "throughput_ratio": dv.get("throughput_ratio_pct"),
            "run_rate_per_operating_day": dv.get("operating_run_rate"),
            "mom_growth_pct": dv.get("mom_growth_pct"),
        })

    is_fin = raw.get("security_context", {}).get("is_financial_authorized", False)
    ct_curing = ft.get("cycle_tyre_curing", 0) or 0
    at_curing = ft.get("auto_tyre_curing", 0) or 0

    # WS04 Manpower — actual service keys
    oct_payroll = ws04.get("october_payroll", {})
    sep_baseline = ws04.get("september_baseline_comparison", {})
    curing_packing_ct = ws06.get("cycle_tyre", {})
    curing_packing_tube = ws06.get("cycle_tube", {})

    # WS05 Compound — actual service keys
    compound_mass = ws05.get("compound_mass_ledger", {})
    fabric_scrap = ws05.get("fabric_and_building_scrap_ledger", {})
    rm_stock = ws05.get("raw_material_warehouse_stock", {})

    # WS07 Commercial — actual service keys
    invoices_count = ws07.get("commercial_invoices_count")
    invoices_total_value = ws07.get("total_invoiced_value_inr", 0)
    top_parties = ws07.get("top_commercial_parties", [])
    top_customers = []
    for p in top_parties:
        top_customers.append({
            "customer_name": p.get("party_name", "Unknown"),
            "invoices": p.get("vouchers", 0),
            "total_amount": p.get("total_amount", 0),
        })

    response_data = {
        "status": "success",
        "month": raw.get("month"),
        "month_name": raw.get("month_name"),
        "year": raw.get("year"),
        "security_context": raw.get("security_context", {}),
        "data": {
            "workspaces": {
                "command": {
                    "telemetry": {
                        "total_tyres_cured": ct_curing + at_curing,
                        "total_tyres_packed": curing_packing_ct.get("packing_net_pcs"),
                        "cycle_tubes_cured": ft.get("cycle_tube_curing"),
                        "cycle_tubes_packed": ft.get("cycle_tube_curing"),
                        "compound_output_kg": ft.get("compound_mixed_kg"),
                        "curing_growth_pct": None,
                    },
                    "spc_baseline": {
                        "operating_days": spc.get("operating_days_count", ft.get("operating_days")),
                        "non_operating_days": ft.get("planned_non_operating_days"),
                        "mean_daily": spc.get("mean_run_rate", ft.get("operating_daily_run_rate")),
                        "std_dev": spc.get("stdev"),
                        "ucl_2sigma": spc.get("upper_screening_limit"),
                        "lcl_2sigma": spc.get("lower_screening_limit"),
                    },
                    "daily_series": daily_series,
                },
                "divisions": divisions,
                "quality": {
                    "first_grade_pcs": quality_grading.get("first_grade_pcs"),
                    "second_grade_pcs": quality_grading.get("second_grade_pcs"),
                    "rejections_pcs": quality_grading.get("rejected_grade_pcs"),
                    "unclassified_cured_pcs": quality_grading.get("unclassified_pcs"),
                    "yield_first_grade_pct": quality_grading.get("first_grade_quality_yield_pct"),
                    "second_grade_pct": quality_grading.get("second_grade_ratio_pct"),
                    "rejection_pct": quality_grading.get("rejection_rate_pct"),
                    "top_skus": top_skus,
                    "audit_reconciliation_note": quality_grading.get("audit_discrepancy_note", ""),
                },
                "manpower": {
                    "plant_floor_scope": {
                        "september_hours": sep_baseline.get("plant_floor_manufacturing_ot_hrs"),
                        "october_hours": ws04.get("plant_floor_manufacturing_ot_hrs"),
                    },
                    "company_wide_scope": {
                        "september_hours": sep_baseline.get("company_wide_ot_hrs"),
                        "october_hours": ws04.get("company_wide_ot_hrs"),
                    },
                    "payroll_october": {
                        "records_count": oct_payroll.get("slips_issued"),
                        "total_ot_amount_disbursed": (
                            "Rs. {:,.2f}".format(oct_payroll.get("payroll_ot_disbursed_inr") or 0)
                            if is_fin and oct_payroll.get("payroll_ot_disbursed_inr") is not None
                            else "RBAC Restricted"
                        ),
                        "individual_salaries": "RBAC Restricted — Contact HR Management",
                    },
                    "audit_findings": {
                        "audit_explanation": (
                            "Plant Floor OT (11 manufacturing depts, Present/Half Day/Late shifts only) "
                            "differs from Company-Wide OT (14 depts including admin, week-off maintenance). "
                            "Sep difference: 9,937 - 7,844 = +2,093 hrs from auxiliary depts and week-off OT shifts."
                        )
                    },
                },
                "compound_raw_material": {
                    "compound_mixing_ledger": {
                        "gross_produced_kg": compound_mass.get("gross_mixed_compound_kg"),
                        "mixing_mill_scrap_kg": compound_mass.get("mixing_mill_variation_kg"),
                        "net_usable_output_kg": compound_mass.get("net_usable_mixed_compound_kg"),
                        "consumed_internally_kg": compound_mass.get("gross_mixed_compound_kg"),
                    },
                    "rm_warehouse_ledger": {
                        "opening_stock_kg": rm_stock.get("opening_balance_kg"),
                        "total_received_kg": rm_stock.get("received_quantity_kg"),
                        "total_used_kg": rm_stock.get("consumed_in_mixing_kg"),
                        "reported_closing_stock_kg": rm_stock.get("recorded_closing_balance_kg"),
                        "arithmetic_closing_kg": rm_stock.get("arithmetic_closing_balance_kg"),
                        "discrepancy_kg": rm_stock.get("audit_discrepancy_kg"),
                        "audit_finding_200kg": {
                            "details": rm_stock.get("audit_discrepancy_note", ""),
                        },
                    },
                    "independent_auto_building_scrap": {
                        "total_scrap_kg": fabric_scrap.get("auto_tyre_building_fabric_scrap_kg"),
                        "reconciliation_note": (
                            "Auto Building Fabric Scrap (3,254.37 kg) originates from tyre-building "
                            "drum cord trimmings. This is a SEPARATE production stream from mixing mill "
                            "compound output. The mixing mill compound ledger contains ZERO scrap. "
                            "Both ledgers are tracked independently."
                        ),
                    },
                },
                "curing_packing_flow": {
                    "cured_units": curing_packing_ct.get("curing_gross_pcs"),
                    "packed_units": curing_packing_ct.get("packing_net_pcs"),
                    "curing_to_packing_throughput_ratio": curing_packing_ct.get("curing_to_packing_throughput_ratio_pct"),
                    "net_period_flow_difference": curing_packing_ct.get("net_period_flow_difference_pcs"),
                    "wip_verification_statement": (
                        "Physical WIP closing count is UNVERIFIED. Net Period Flow Difference "
                        "(Cured minus Packed = +2,412 pcs) represents floor buffer between curing "
                        "presses and packaging. Opening WIP baseline is not yet established in ERP."
                    ),
                },
                "commercial": {
                    "total_invoices_count": invoices_count,
                    "total_invoiced_value_inr": invoices_total_value,
                    "top_customers": top_customers,
                },
                "audit_register": {
                    "directives": ws08.get("directives", []),
                },
            }
        }
    }
    return Response(response_data)


def _preload_plant_telemetry(start_date, end_date):
    """Preload all division production, mixing, manual, and plant log data for a date range in 8 bulk queries."""
    mixing_entries = {
        m.date: m for m in MixingEntry.objects.filter(date__range=[start_date, end_date])
    }

    ct_entries = (
        CycleTyreEntry.objects.filter(entry_type="production", date__range=[start_date, end_date])
        .exclude(bucket="rfm_stock")
        .exclude(tyre_item__size__iexact="RFM")
        .exclude(tyre_item__brand__icontains="Return From Market")
        .select_related("tyre_item")
    )
    ct_by_date = {}
    for entry in ct_entries:
        d = entry.date
        row = ct_by_date.setdefault(d, {"curing": 0, "first": 0, "second": 0, "rejected": 0, "theo_kg": 0.0})
        curing = entry.all_curing or entry.quantity or 0
        wt = float(entry.tyre_item.weight or 0) if entry.tyre_item else 0.0
        row["curing"] += curing
        row["first"] += entry.first_grade or 0
        row["second"] += entry.second_grade or 0
        row["rejected"] += entry.rejected_grade or 0
        row["theo_kg"] += curing * wt

    ct_manual = {
        m.date: m for m in CycleTyreDailyManualEntry.objects.filter(date__range=[start_date, end_date])
    }

    at_entries = (
        DailyEntry.objects.filter(entry_type="production", date__range=[start_date, end_date])
        .exclude(bucket="rfm_ok_tyre")
        .select_related("tyre_item")
    )
    at_by_date = {}
    for entry in at_entries:
        d = entry.date
        row = at_by_date.setdefault(d, {"curing": 0, "first": 0, "second": 0, "third": 0, "lose": 0, "theo_kg": 0.0})
        curing = entry.all_curing or entry.production_tyre or entry.quantity or 0
        pt = entry.production_tyre or 0
        sec = entry.second_grade or 0
        thi = entry.third_grade or 0
        rep = entry.repair or 0
        if curing > 0 and pt > 0 and abs(curing - (pt + sec + thi)) <= max(rep, 5):
            first_qty = pt
        elif (entry.quantity or 0) > 0:
            first_qty = entry.quantity
        else:
            first_qty = max(0, curing - sec - thi - (entry.lose_tyre or 0))
        wt = float(entry.tyre_item.weight or 0) if entry.tyre_item else 0.0
        row["curing"] += curing
        row["first"] += first_qty
        row["second"] += sec
        row["third"] += thi
        row["lose"] += entry.lose_tyre or 0
        row["theo_kg"] += curing * wt

    at_manual = {
        m.date: m for m in DailyProductionManualEntry.objects.filter(date__range=[start_date, end_date])
    }

    tb_entries = (
        CycleTubeEntry.objects.filter(entry_type="production", date__range=[start_date, end_date])
        .exclude(bucket="rfm_stock")
        .exclude(tube_item__sku="CTBRFM1")
        .exclude(tube_item__size__iexact="RFM")
        .select_related("tube_item")
    )
    tb_by_date = {}
    for entry in tb_entries:
        d = entry.date
        row = tb_by_date.setdefault(d, {"curing": 0, "first": 0, "second": 0, "third": 0, "theo_kg": 0.0})
        qty = entry.quantity or 0
        wt = float(entry.tube_item.weight or 0) if entry.tube_item else 0.0
        grade = classify_tube_grade(entry)
        row["curing"] += qty
        if grade == "second":
            row["second"] += qty
        elif grade == "third":
            row["third"] += qty
        else:
            row["first"] += qty
        row["theo_kg"] += qty * wt

    tb_manual = {
        m.date: m for m in CycleTubeDailyManualEntry.objects.filter(date__range=[start_date, end_date])
    }
    perf_logs = {
        l.date: l for l in PlantPerformanceDailyLog.objects.filter(date__range=[start_date, end_date])
    }

    return {
        "mixing": mixing_entries,
        "ct": ct_by_date,
        "ct_man": ct_manual,
        "at": at_by_date,
        "at_man": at_manual,
        "tb": tb_by_date,
        "tb_man": tb_manual,
        "logs": perf_logs,
    }


def _build_day_breakdown_bucket(cur_date, telemetry):
    """Build normalized daily metrics for all 3 divisions and combined factory totals."""
    mix_e = telemetry["mixing"].get(cur_date)
    log = telemetry["logs"].get(cur_date)
    ct_d = telemetry["ct"].get(cur_date, {})
    ct_man = telemetry["ct_man"].get(cur_date)
    at_d = telemetry["at"].get(cur_date, {})
    at_man = telemetry["at_man"].get(cur_date)
    tb_d = telemetry["tb"].get(cur_date, {})
    tb_man = telemetry["tb_man"].get(cur_date)

    # Mixing per division
    if mix_e:
        mix_ct = round(
            safe_float(mix_e.compound_ct) + safe_float(mix_e.compound_cc) + safe_float(mix_e.compound_crt)
            + safe_float(mix_e.compound_ncc) + safe_float(mix_e.compound_nct) + safe_float(mix_e.compound_nrt)
            + safe_float(mix_e.compound_tar),
            2,
        )
        mix_at = round(
            safe_float(mix_e.compound_auto_tyre) + safe_float(mix_e.compound_lcv_tyre)
            + safe_float(mix_e.compound_auto_calender) + safe_float(mix_e.compound_tractor),
            2,
        )
        mix_tb = round(safe_float(mix_e.compound_cycle_tube) + safe_float(mix_e.compound_moulding_tube), 2)
        mix_actual = round(safe_float(mix_e.compound_total), 2)
    else:
        mix_ct = mix_at = mix_tb = mix_actual = 0.0
    mix_var = safe_float(log.mixing_variation) if log else 0.0
    mix_final = round(mix_actual + mix_var, 2)

    # Cycle Tyre
    ct_cur = ct_d.get("curing", 0)
    ct_first = ct_d.get("first", 0)
    ct_sec = ct_d.get("second", 0)
    ct_rej = ct_d.get("rejected", 0)
    ct_pack = safe_int(ct_man.packing_pcs) if ct_man else 0
    ct_wt_theo = round(ct_d.get("theo_kg", 0.0), 2)
    ct_wt_act = safe_float(ct_man.parchi_kg) if ct_man else 0.0
    ct_theo_comp = round(ct_wt_theo * 0.825, 2)
    ct_waste = round(
        (safe_float(ct_man.chakka) + safe_float(ct_man.calander_bias_cutt) + safe_float(ct_man.packing_wastage) + safe_float(ct_man.tar))
        if ct_man else 0.0,
        2,
    )

    # Auto Tyre
    at_cur = at_d.get("curing", 0)
    at_first = at_d.get("first", 0)
    at_sec = at_d.get("second", 0)
    at_third = at_d.get("third", 0)
    at_lose = at_d.get("lose", 0)
    at_bld = safe_int(log.auto_building_prod_num) if log else 0
    at_wt_theo = round(at_d.get("theo_kg", 0.0), 2)
    at_wt_act = safe_float(at_man.parchi_kg) if at_man else 0.0
    at_theo_comp = round(at_wt_theo * 0.877, 2)
    at_waste = round(safe_float(at_man.wastage) if at_man else 0.0, 2)
    at_fab_scrap = round(safe_float(log.auto_building_fab_scrap) if log else 0.0, 2)

    # Cycle Tube
    tb_cur = tb_d.get("curing", 0)
    tb_first = tb_d.get("first", 0)
    tb_sec = tb_d.get("second", 0)
    tb_third = tb_d.get("third", 0)
    tb_wt_theo = round(tb_d.get("theo_kg", 0.0), 2)
    tb_wt_act = round(safe_float(tb_man.actual_wt_gross) if tb_man else 0.0, 2)
    tb_theo_comp = round(max(0.0, tb_wt_theo - (tb_cur * 0.015)), 2) if tb_cur > 0 else 0.0
    tb_waste = round(safe_float(tb_man.total_tube_waste) if tb_man else 0.0, 2)

    cal_fab_scrap = safe_float(log.calender_fab_scrap) if log else 0.0
    cal_com_scrap = safe_float(log.calender_com_scrap) if log else 0.0
    fab_cal_scrap = round(cal_fab_scrap + cal_com_scrap + at_fab_scrap, 2)

    tot_cur = ct_cur + at_cur + tb_cur
    tot_first = ct_first + at_first + tb_first
    tot_sec = ct_sec + at_sec + tb_sec
    tot_third_rej = ct_rej + at_third + at_lose + tb_third
    tot_wt_act = round(ct_wt_act + at_wt_act + tb_wt_act, 2)
    tot_wt_theo = round(ct_wt_theo + at_wt_theo + tb_wt_theo, 2)
    tot_theo_comp = round(ct_theo_comp + at_theo_comp + tb_theo_comp, 2)
    tot_waste = round(ct_waste + at_waste + tb_waste, 2)

    is_active = (tot_cur > 0) or (mix_actual > 0) or (tot_wt_act > 0) or (tot_waste > 0)

    return {
        "date": cur_date.strftime("%Y-%m-%d"),
        "day": cur_date.strftime("%a"),
        "is_active": is_active,
        "cycle_tyre": {
            "curing": ct_cur, "packing": ct_pack, "first_grade": ct_first,
            "second_grade": ct_sec, "rejected": ct_rej,
            "first_grade_pct": safe_div(ct_first * 100, ct_cur),
            "mix_kg": mix_ct, "theo_comp": ct_theo_comp,
            "comp_var": round(mix_ct - ct_theo_comp, 2),
            "wt_actual": ct_wt_act, "wt_theo": ct_wt_theo,
            "wt_diff": round(ct_wt_act - ct_wt_theo, 2),
            "wastage_kg": ct_waste, "wastage_pct": safe_div(ct_waste * 100, mix_ct),
        },
        "auto_tyre": {
            "curing": at_cur, "packing": at_cur, "building": at_bld,
            "first_grade": at_first, "second_grade": at_sec, "third_grade": at_third, "lose": at_lose,
            "first_grade_pct": safe_div(at_first * 100, at_cur),
            "mix_kg": mix_at, "theo_comp": at_theo_comp,
            "comp_var": round(mix_at - at_theo_comp, 2),
            "wt_actual": at_wt_act, "wt_theo": at_wt_theo,
            "wt_diff": round(at_wt_act - at_wt_theo, 2),
            "wastage_kg": at_waste, "wastage_pct": safe_div(at_waste * 100, mix_at),
            "fab_scrap": at_fab_scrap,
        },
        "cycle_tube": {
            "curing": tb_cur, "packing": tb_cur, "first_grade": tb_first,
            "second_grade": tb_sec, "third_grade": tb_third,
            "first_grade_pct": safe_div(tb_first * 100, tb_cur),
            "mix_kg": mix_tb, "theo_comp": tb_theo_comp,
            "comp_var": round(mix_tb - tb_theo_comp, 2),
            "wt_actual": tb_wt_act, "wt_theo": tb_wt_theo,
            "wt_diff": round(tb_wt_act - tb_wt_theo, 2),
            "wastage_kg": tb_waste, "wastage_pct": safe_div(tb_waste * 100, mix_tb),
        },
        "factory_all": {
            "curing": tot_cur, "packing": ct_pack + at_cur + tb_cur,
            "first_grade": tot_first, "second_grade": tot_sec, "third_rej": tot_third_rej,
            "first_grade_pct": safe_div(tot_first * 100, tot_cur),
            "mix_kg": mix_actual, "mix_final": mix_final, "theo_comp": tot_theo_comp,
            "comp_var": round(mix_actual - tot_theo_comp, 2),
            "wt_actual": tot_wt_act, "wt_theo": tot_wt_theo,
            "wt_diff": round(tot_wt_act - tot_wt_theo, 2),
            "wastage_kg": tot_waste, "wastage_pct": safe_div(tot_waste * 100, mix_actual),
            "fab_cal_scrap": fab_cal_scrap,
        },
    }


def _aggregate_breakdown_buckets(day_buckets, meta=None):
    """Roll up a list of daily breakdown buckets into a uniform weekly/monthly/totals summary."""
    ct_sum = {"curing": 0, "packing": 0, "first_grade": 0, "second_grade": 0, "rejected": 0,
              "mix_kg": 0.0, "theo_comp": 0.0, "wt_actual": 0.0, "wt_theo": 0.0, "wastage_kg": 0.0}
    at_sum = {"curing": 0, "packing": 0, "building": 0, "first_grade": 0, "second_grade": 0,
              "third_grade": 0, "lose": 0, "mix_kg": 0.0, "theo_comp": 0.0,
              "wt_actual": 0.0, "wt_theo": 0.0, "wastage_kg": 0.0, "fab_scrap": 0.0}
    tb_sum = {"curing": 0, "packing": 0, "first_grade": 0, "second_grade": 0, "third_grade": 0,
              "mix_kg": 0.0, "theo_comp": 0.0, "wt_actual": 0.0, "wt_theo": 0.0, "wastage_kg": 0.0}
    fa_sum = {"curing": 0, "packing": 0, "first_grade": 0, "second_grade": 0, "third_rej": 0,
              "mix_kg": 0.0, "mix_final": 0.0, "theo_comp": 0.0, "wt_actual": 0.0,
              "wt_theo": 0.0, "wastage_kg": 0.0, "fab_cal_scrap": 0.0}

    active_days = 0
    for d in day_buckets:
        if d.get("is_active"):
            active_days += 1
        for k in ct_sum:
            ct_sum[k] += d["cycle_tyre"][k]
        for k in at_sum:
            at_sum[k] += d["auto_tyre"][k]
        for k in tb_sum:
            tb_sum[k] += d["cycle_tube"][k]
        for k in fa_sum:
            fa_sum[k] += d["factory_all"][k]

    def finalize_div(s, rej_key=None):
        res = dict(s)
        for fk in ("mix_kg", "mix_final", "theo_comp", "wt_actual", "wt_theo", "wastage_kg", "fab_scrap", "fab_cal_scrap"):
            if fk in res:
                res[fk] = round(res[fk], 2)
        res["first_grade_pct"] = safe_div(res["first_grade"] * 100, res["curing"])
        res["wastage_pct"] = safe_div(res["wastage_kg"] * 100, res["mix_kg"])
        res["comp_var"] = round(res["mix_kg"] - res["theo_comp"], 2)
        res["wt_diff"] = round(res["wt_actual"] - res["wt_theo"], 2)
        res["avg_per_op_day"] = round(res["curing"] / active_days, 1) if active_days > 0 else 0.0
        return res

    out = {
        **(meta or {}),
        "days_count": len(day_buckets),
        "active_days": active_days,
        "cycle_tyre": finalize_div(ct_sum),
        "auto_tyre": finalize_div(at_sum),
        "cycle_tube": finalize_div(tb_sum),
        "factory_all": finalize_div(fa_sum),
    }
    return out


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def plant_breakdown_api(request):
    """
    Unified Daily, Weekly & Monthly Breakdown API for all 3 divisions
    (Cycle Tyre, Auto Tyre, Cycle Tube) and Combined Factory Totals.
    """
    month_str = request.query_params.get("month")
    today = datetime.date.today()

    if month_str:
        try:
            year, month = map(int, month_str.split("-"))
        except ValueError:
            year, month = today.year, today.month
    else:
        year, month = today.year, today.month

    num_days = calendar.monthrange(year, month)[1]
    sel_start = datetime.date(year, month, 1)
    sel_end = datetime.date(year, month, num_days)

    # Multi-month FY window: Apr of fiscal year up to max(sel_end, end of current month)
    fy_start_year = year if month >= 4 else year - 1
    fy_start = datetime.date(fy_start_year, 4, 1)
    cur_month_end = datetime.date(today.year, today.month, calendar.monthrange(today.year, today.month)[1])
    range_end = max(sel_end, cur_month_end)
    range_start = min(fy_start, sel_start)

    telemetry = _preload_plant_telemetry(range_start, range_end)

    # Build daily breakdown for the selected month + weekly buckets (Mon-Sun clipped to month)
    daily_rows = []
    weeks_map = {}
    for d_num in range(1, num_days + 1):
        cur_dt = datetime.date(year, month, d_num)
        bucket = _build_day_breakdown_bucket(cur_dt, telemetry)
        daily_rows.append(bucket)

        # Mon-Sun week index within selected month
        first_monday_offset = sel_start.weekday()  # 0=Mon..6=Sun
        wk_idx = ((d_num - 1 + first_monday_offset) // 7) + 1
        weeks_map.setdefault(wk_idx, []).append(bucket)

    weekly_rows = []
    for wk_idx in sorted(weeks_map.keys()):
        wk_days = weeks_map[wk_idx]
        w_start = wk_days[0]["date"]
        w_end = wk_days[-1]["date"]
        d1 = datetime.datetime.strptime(w_start, "%Y-%m-%d").strftime("%d %b")
        d2 = datetime.datetime.strptime(w_end, "%Y-%m-%d").strftime("%d %b")
        lbl = f"Week {wk_idx} ({d1} – {d2})" if d1 != d2 else f"Week {wk_idx} ({d1})"
        weekly_rows.append(
            _aggregate_breakdown_buckets(
                wk_days,
                meta={"week_no": wk_idx, "label": lbl, "start_date": w_start, "end_date": w_end},
            )
        )

    # Build monthly rows across [range_start .. range_end], filtering out empty pre-data months
    monthly_all_raw = []
    m_cur = range_start.replace(day=1)
    while m_cur <= range_end:
        m_days_cnt = calendar.monthrange(m_cur.year, m_cur.month)[1]
        m_days = [
            _build_day_breakdown_bucket(datetime.date(m_cur.year, m_cur.month, dd), telemetry)
            for dd in range(1, m_days_cnt + 1)
        ]
        m_agg = _aggregate_breakdown_buckets(
            m_days,
            meta={
                "month": f"{m_cur.year}-{m_cur.month:02d}",
                "label": m_cur.strftime("%b %Y"),
                "full_label": m_cur.strftime("%B %Y"),
                "start_date": m_cur.strftime("%Y-%m-%d"),
                "end_date": datetime.date(m_cur.year, m_cur.month, m_days_cnt).strftime("%Y-%m-%d"),
            },
        )
        monthly_all_raw.append((m_agg, m_days))
        if m_cur.month == 12:
            m_cur = datetime.date(m_cur.year + 1, 1, 1)
        else:
            m_cur = datetime.date(m_cur.year, m_cur.month + 1, 1)

    selected_month_key = f"{year}-{month:02d}"
    monthly_rows = [
        m_agg for m_agg, _ in monthly_all_raw
        if m_agg["active_days"] > 0 or m_agg["month"] == selected_month_key
    ]
    monthly_days_all = [
        d for m_agg, m_days in monthly_all_raw
        if m_agg["active_days"] > 0 or m_agg["month"] == selected_month_key
        for d in m_days
    ]

    month_totals = _aggregate_breakdown_buckets(
        daily_rows,
        meta={"month": selected_month_key, "label": f"{calendar.month_name[month]} {year}"},
    )
    monthly_grand_totals = _aggregate_breakdown_buckets(
        monthly_days_all,
        meta={"label": f"FY All Active Months ({len(monthly_rows)} mos)"},
    )

    return Response({
        "status": "success",
        "month": selected_month_key,
        "month_name": calendar.month_name[month],
        "year": year,
        "selected_summary": month_totals,
        "daily": daily_rows,
        "daily_totals": month_totals,
        "weekly": weekly_rows,
        "weekly_totals": month_totals,
        "monthly": monthly_rows,
        "monthly_totals": monthly_grand_totals,
    })

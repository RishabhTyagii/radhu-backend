import datetime
import re
from decimal import Decimal
from calendar import monthrange

from django.db import transaction
from django.db.models import Sum, Q, Count
from django.shortcuts import get_object_or_404
from django.utils import timezone

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status

from .models import (
    Department, Employee, LeaveBalance, Attendance, Production,
    Advance, Bonus, Deduction, Salary, WorkerItemRate,
)
from .serializers import (
    DepartmentSerializer, EmployeeSerializer, AttendanceSerializer,
    ProductionSerializer, AdvanceSerializer, BonusSerializer,
    DeductionSerializer, SalarySerializer,
)

# Dashboard
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def dashboard(request):
    today = datetime.date.today()
    total_employees = Employee.objects.filter(status="Active").count()
    total_departments = Department.objects.count()

    today_present = Attendance.objects.filter(date=today, status__in=["Present", "Half Day"]).count()
    today_absent = Attendance.objects.filter(date=today, status="Absent").count()

    month_start = today.replace(day=1)
    month_salary = Salary.objects.filter(month=today.month, year=today.year).aggregate(total=Sum("net_salary"))["total"] or 0

    recent_attendance = Attendance.objects.filter(date=today).select_related("employee", "employee__department")[:10]
    recent_employees = Employee.objects.all().order_by("-created_at")[:5]

    return Response({
        "stats": {
            "total_employees": total_employees,
            "total_departments": total_departments,
            "today_present": today_present,
            "today_absent": today_absent,
            "month_salary": str(month_salary),
        },
        "recent_attendance": AttendanceSerializer(recent_attendance, many=True).data,
        "recent_employees": EmployeeSerializer(recent_employees, many=True).data,
    })


# Departments
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def department_list(request):
    if request.method == "GET":
        deps = Department.objects.all()
        return Response(DepartmentSerializer(deps, many=True).data)

    serializer = DepartmentSerializer(data=request.data)
    if serializer.is_valid():
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(["PUT", "DELETE"])
@permission_classes([IsAuthenticated])
def department_detail(request, pk):
    dep = get_object_or_404(Department, pk=pk)
    if request.method == "DELETE":
        dep.delete()
        return Response({"ok": True})

    serializer = DepartmentSerializer(dep, data=request.data, partial=True)
    if serializer.is_valid():
        serializer.save()
        return Response(serializer.data)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


# Employees
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def employee_list(request):
    if request.method == "GET":
        status_filter = request.query_params.get("status", "Active")
        dept_id = request.query_params.get("department")
        search = request.query_params.get("search", "").strip()

        qs = Employee.objects.all()
        if status_filter and status_filter != "all":
            qs = qs.filter(status=status_filter)
        if dept_id:
            qs = qs.filter(department_id=dept_id)
        if search:
            qs = qs.filter(
                Q(name__icontains=search) |
                Q(employee_code__icontains=search) |
                Q(mobile__icontains=search) |
                Q(designation__icontains=search)
            )

        return Response(EmployeeSerializer(qs, many=True).data)

    serializer = EmployeeSerializer(data=request.data)
    if serializer.is_valid():
        emp = serializer.save()
        LeaveBalance.objects.get_or_create(employee=emp, year=datetime.date.today().year, defaults={"cl_balance": 7, "el_balance": 13})
        return Response(EmployeeSerializer(emp).data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(["GET", "PUT", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def employee_detail(request, pk):
    emp = get_object_or_404(Employee, pk=pk)
    if request.method == "DELETE":
        emp.delete()
        return Response({"ok": True})
    elif request.method in ["PUT", "PATCH"]:
        serializer = EmployeeSerializer(emp, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    # GET - Full Employee Detail with month-wise attendance, production, leave balance, salary
    today = datetime.date.today()
    month_param = request.query_params.get("month", f"{today.year}-{today.month:02d}")
    try:
        parts = month_param.split("-")
        year, month = int(parts[0]), int(parts[1])
    except (ValueError, IndexError):
        year, month = today.year, today.month

    # Attendance for month
    attendance_qs = Attendance.objects.filter(employee=emp, date__year=year, date__month=month).order_by("date")
    present_days = attendance_qs.filter(status="Present").count()
    half_days = attendance_qs.filter(status="Half Day").count()
    absent_days = attendance_qs.filter(status="Absent").count()
    total_work_hrs = attendance_qs.aggregate(t=Sum("working_hours"))["t"] or Decimal("0")
    total_ot_hrs = attendance_qs.aggregate(t=Sum("overtime_hours"))["t"] or Decimal("0")
    cl_used = attendance_qs.filter(leave_type="CL").count()
    el_used = attendance_qs.filter(leave_type="EL").count()
    lop_days = attendance_qs.filter(leave_type="LOP").count()

    # Leave Balance
    lb, _ = LeaveBalance.objects.get_or_create(employee=emp, year=year, defaults={"cl_balance": 7, "el_balance": 13})

    # Production for month
    production_qs = Production.objects.filter(employee=emp, date__year=year, date__month=month).order_by("date")
    total_prod_qty = production_qs.aggregate(t=Sum("quantity"))["t"] or Decimal("0")
    total_prod_amount = production_qs.aggregate(t=Sum("total_amount"))["t"] or Decimal("0")
    production_days = production_qs.values('date').distinct().count()

    prod_dates = list(production_qs.values_list("date", flat=True))
    att_present_dates = set([a.date for a in attendance_qs if a.status in ["Present", "Holiday", "Half Day"]])
    all_active_dates = att_present_dates.union(set(prod_dates))
    
    absent_dates = set([a.date for a in attendance_qs if a.status == "Absent"])
    real_absent_days = len(absent_dates - set(prod_dates))

    # Salary for month
    salary = Salary.objects.filter(employee=emp, month=month, year=year).first()

    # Advances, Bonuses, Deductions for month
    advances = Advance.objects.filter(employee=emp, date__year=year, date__month=month)
    bonuses = Bonus.objects.filter(employee=emp, date__year=year, date__month=month)
    deductions = Deduction.objects.filter(employee=emp, date__year=year, date__month=month)

    total_advance = advances.aggregate(t=Sum("amount"))["t"] or Decimal("0")
    total_bonus = bonuses.aggregate(t=Sum("amount"))["t"] or Decimal("0")
    total_deduction = deductions.aggregate(t=Sum("amount"))["t"] or Decimal("0")

    # All salary history
    salary_history = Salary.objects.filter(employee=emp).order_by("-year", "-month")[:12]

    return Response({
        "employee": EmployeeSerializer(emp).data,
        "year": year,
        "month": month,
        "month_str": f"{year:04d}-{month:02d}",
        "attendance_stats": {
            "present_days": present_days,
            "half_days": half_days,
            "absent_days": real_absent_days,
            "total_active_days": len(all_active_dates),
            "total_work_hrs": str(total_work_hrs),
            "total_ot_hrs": str(total_ot_hrs),
            "cl_used": cl_used,
            "el_used": el_used,
            "lop_days": lop_days,
        },
        "leave_balance": {
            "cl_balance": lb.cl_balance,
            "el_balance": lb.el_balance,
        },
        "attendance_list": AttendanceSerializer(attendance_qs, many=True).data,
        "production_stats": {
            "total_qty": str(total_prod_qty),
            "total_amount": str(total_prod_amount),
            "production_days": production_days,
        },
        "production_list": ProductionSerializer(production_qs, many=True).data,
        "adjustments": {
            "advances": AdvanceSerializer(advances, many=True).data,
            "bonuses": BonusSerializer(bonuses, many=True).data,
            "deductions": DeductionSerializer(deductions, many=True).data,
            "total_advance": str(total_advance),
            "total_bonus": str(total_bonus),
            "total_deduction": str(total_deduction),
        },
        "current_salary": SalarySerializer(salary).data if salary else None,
        "salary_history": SalarySerializer(salary_history, many=True).data,
    })


# Attendance
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def attendance_list(request):
    if request.method == "GET":
        date_param = request.query_params.get("date") or str(datetime.date.today())
        emp_id = request.query_params.get("employee")

        qs = Attendance.objects.select_related("employee", "employee__department").filter(date=date_param)
        if emp_id:
            qs = qs.filter(employee_id=emp_id)

        return Response({
            "date": date_param,
            "attendance": AttendanceSerializer(qs, many=True).data,
        })

    serializer = AttendanceSerializer(data=request.data)
    if serializer.is_valid():
        serializer.save(created_by=request.user)
        return Response(serializer.data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def bulk_attendance(request):
    date_val = request.data.get("date") or str(datetime.date.today())
    entries = request.data.get("entries", [])
    
    created_count = 0
    with transaction.atomic():
        for entry in entries:
            emp_id = entry.get("employee_id")
            if not emp_id: continue
            att_status = entry.get("status", "Present")
            wh_val = entry.get("working_hours")
            try:
                wh = Decimal(str(wh_val)) if wh_val not in [None, ""] else (Decimal("0") if att_status in ["Absent", "Week Off"] else Decimal("8"))
            except Exception:
                wh = Decimal("0") if att_status in ["Absent", "Week Off"] else Decimal("8")
            
            ot_val = entry.get("overtime_hours")
            try:
                ot = Decimal(str(ot_val)) if ot_val not in [None, ""] else Decimal("0")
            except Exception:
                ot = Decimal("0")
            leave_type = entry.get("leave_type", "")
            remarks = entry.get("remarks", "").strip()
            
            # Leave Balance adjustment
            year = int(str(date_val).split('-')[0])
            att_obj = Attendance.objects.filter(employee_id=emp_id, date=date_val).first()
            old_leave_type = att_obj.leave_type if att_obj else ""
            
            if old_leave_type != leave_type:
                lb, _ = LeaveBalance.objects.get_or_create(employee_id=emp_id, year=year)
                if old_leave_type == "CL": lb.cl_balance += 1
                elif old_leave_type == "EL": lb.el_balance += 1
                if leave_type == "CL": lb.cl_balance -= 1
                elif leave_type == "EL": lb.el_balance -= 1
                lb.save()
            
            Attendance.objects.update_or_create(
                employee_id=emp_id,
                date=date_val,
                defaults={
                    "status": att_status,
                    "working_hours": wh,
                    "overtime_hours": ot,
                    "leave_type": leave_type,
                    "remarks": remarks,
                    "created_by": request.user,
                }
            )
            created_count += 1
            
    return Response({"ok": True, "count": created_count, "date": date_val})


# Production (Piece-rate work)
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def production_list(request):
    if request.method == "GET":
        date_param = request.query_params.get("date")
        emp_id = request.query_params.get("employee")

        qs = Production.objects.select_related("employee").all()
        if date_param:
            qs = qs.filter(date=date_param)
        if emp_id:
            qs = qs.filter(employee_id=emp_id)

        return Response(ProductionSerializer(qs[:100], many=True).data)

    serializer = ProductionSerializer(data=request.data)
    if serializer.is_valid():
        prod = serializer.save(created_by=request.user)
        # Permanently save the rate for this worker+item combination
        if prod.rate and prod.rate > 0:
            from .models import WorkerItemRate
            WorkerItemRate.objects.update_or_create(
                employee=prod.employee,
                product_name=prod.product_name,
                defaults={"rate": prod.rate}
            )
        return Response(serializer.data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def production_items(request):
    # Optional: filter by employee to show relevant items for their department
    emp_id = request.query_params.get("employee_id")
    dept_name = ""
    if emp_id:
        try:
            emp = Employee.objects.select_related("department").get(pk=emp_id)
            dept_name = (emp.department.name if emp.department else "").lower()
        except Exception:
            pass

    names = set()

    # For Cycle Press workers — show CycleTyre items only
    if "cycle press" in dept_name:
        try:
            from cycletyres.models import CycleTyreItem
            for ct in CycleTyreItem.objects.filter(is_active=True):
                n = str(ct).strip()
                # Remove weight bracket from name for cleaner display
                import re
                n = re.sub(r'\s*\[.*?kg\]', '', n).strip()
                if n:
                    names.add(n)
        except Exception:
            pass
        return Response(sorted(list(names)))

    # Default: all items from all sources
    try:
        from stock.models import TyreItem
        for t in TyreItem.objects.all():
            n = f"{t.tyre} {t.pattern} {t.type}".strip()
            if n:
                names.add(n)
    except Exception:
        pass

    try:
        from cycletyres.models import CycleTyreItem
        for ct in CycleTyreItem.objects.filter(is_active=True):
            parts = [str(ct.size), str(ct.box_type), str(ct.material), str(ct.brand)]
            n = " ".join(p for p in parts if p and p.strip()).strip()
            if n:
                names.add(n)
    except Exception:
        pass

    try:
        from cycletube.models import CycleTubeItem
        for tu in CycleTubeItem.objects.filter(is_active=True):
            size = getattr(tu, 'size', '')
            brand = getattr(tu, 'brand', '')
            ttype = getattr(tu, 'type', getattr(tu, 'valve_type', ''))
            n = f"{size} {brand} {ttype}".strip()
            if n:
                names.add(n)
    except Exception:
        pass

    return Response(sorted(list(names)))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def production_last_rate(request):
    from .models import WorkerItemRate
    emp_id = request.query_params.get("employee_id")
    product_name = request.query_params.get("product_name")

    if not emp_id or not product_name:
        return Response({"rate": 0})

    # First check permanent WorkerItemRate table
    saved = WorkerItemRate.objects.filter(employee_id=emp_id, product_name__iexact=product_name).first()
    if saved and saved.rate:
        return Response({"rate": str(saved.rate), "source": "saved"})

    # Fallback: last production record
    last_prod = Production.objects.filter(employee_id=emp_id, product_name__iexact=product_name).order_by("-date", "-id").first()
    return Response({"rate": str(last_prod.rate) if last_prod else 0, "source": "history"})


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def production_detail(request, pk):
    prod = get_object_or_404(Production, pk=pk)
    prod.delete()
    return Response({"ok": True})


# Advance
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def advance_list(request):
    if request.method == "GET":
        qs = Advance.objects.select_related("employee").all()[:100]
        return Response(AdvanceSerializer(qs, many=True).data)

    serializer = AdvanceSerializer(data=request.data)
    if serializer.is_valid():
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def advance_detail(request, pk):
    adv = get_object_or_404(Advance, pk=pk)
    adv.delete()
    return Response({"ok": True})


# Bonus
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def bonus_list(request):
    if request.method == "GET":
        qs = Bonus.objects.select_related("employee").all()[:100]
        return Response(BonusSerializer(qs, many=True).data)

    serializer = BonusSerializer(data=request.data)
    if serializer.is_valid():
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def bonus_detail(request, pk):
    bon = get_object_or_404(Bonus, pk=pk)
    bon.delete()
    return Response({"ok": True})


# Deduction
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def deduction_list(request):
    if request.method == "GET":
        qs = Deduction.objects.select_related("employee").all()[:100]
        return Response(DeductionSerializer(qs, many=True).data)

    serializer = DeductionSerializer(data=request.data)
    if serializer.is_valid():
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(["DELETE"])
@permission_classes([IsAuthenticated])
def deduction_detail(request, pk):
    ded = get_object_or_404(Deduction, pk=pk)
    ded.delete()
    return Response({"ok": True})


# Salary Engine
def sync_all_cycletyre_entries():
    try:
        from cycletyres.models import CycleTyreEntry
        entries = CycleTyreEntry.objects.filter(linked_employee_id__isnull=False)
        for e in entries:
            try:
                emp = Employee.objects.get(pk=e.linked_employee_id)
            except Employee.DoesNotExist:
                continue
            
            qty = Decimal(str(e.first_grade + e.second_grade)) if (e.first_grade + e.second_grade) > 0 else Decimal(str(e.quantity))
            if qty <= 0:
                continue
            
            prod_name = str(e.tyre_item)
            name_clean = re.sub(r'\s*\[.*?kg\]', '', prod_name, flags=re.IGNORECASE).strip()
            
            r = WorkerItemRate.objects.filter(employee=emp, product_name__iexact=prod_name).first()
            if not r or not r.rate:
                r = WorkerItemRate.objects.filter(employee=emp, product_name__iexact=name_clean).first()
            rate = r.rate if (r and r.rate) else Decimal('0')
            
            if rate == 0:
                p_prev = Production.objects.filter(employee=emp, product_name__iexact=prod_name).exclude(rate=0).first()
                if not p_prev or not p_prev.rate:
                    p_prev = Production.objects.filter(employee=emp, product_name__iexact=name_clean).exclude(rate=0).first()
                if p_prev and p_prev.rate:
                    rate = p_prev.rate

            tot_amt = qty * rate
            rem_tag = 'CTEntry#' + str(e.id)
            
            p = Production.objects.filter(remarks__icontains=rem_tag).first()
            if not p:
                p = Production.objects.filter(employee=emp, date=e.date, product_name=prod_name, quantity=qty).first()
                if not p:
                    p = Production.objects.filter(employee=emp, date=e.date, product_name=prod_name).first()
            
            if p:
                p.employee = emp
                p.date = e.date
                p.product_name = prod_name
                p.quantity = qty
                p.rate = rate
                p.total_amount = tot_amt
                curr_rem = p.remarks or ''
                if rem_tag not in curr_rem:
                    p.remarks = (curr_rem + ' [' + rem_tag + ']').strip()
                p.save()
            else:
                Production.objects.create(
                    employee=emp,
                    date=e.date,
                    product_name=prod_name,
                    quantity=qty,
                    rate=rate,
                    total_amount=tot_amt,
                    remarks='From Cycle Tyre Entry [' + rem_tag + ']'
                )
    except Exception as err:
        print('Error in sync_all_cycletyre_entries:', err)

def _compute_salary_metrics(emp, attendances, productions, bonus_amt=Decimal("0"), adv_amt=Decimal("0"), ded_amt=Decimal("0"), monthly_basis_days=26):
    """
    Compute salary & attendance metrics uniformly:
    - Monthly: (basic_salary / 26) * (Present + 0.5*HalfDay + CL + EL + Holiday)
    - Dihari (Daily Wages): (basic_salary / 30) * Active Days (Present + 0.5*HalfDay + extra Production days)
    """
    att_list = list(attendances)
    prod_list = list(productions)

    present_days = sum(1 for a in att_list if a.status == "Present")
    half_days = sum(1 for a in att_list if a.status == "Half Day")
    holiday_days = sum(1 for a in att_list if a.status == "Holiday")
    cl_days = sum(1 for a in att_list if a.leave_type == "CL")
    el_days = sum(1 for a in att_list if a.leave_type == "EL")
    lop_days = sum(1 for a in att_list if a.leave_type == "LOP")
    paid_leave_holiday = holiday_days + cl_days + el_days

    worked_att_dates = {a.date for a in att_list if a.status in ("Present", "Half Day")}
    prod_dates = {p.date for p in prod_list}
    extra_prod_days = len(prod_dates - worked_att_dates)
    active_days = (
        Decimal(str(present_days))
        + (Decimal(str(half_days)) * Decimal("0.5"))
        + Decimal(str(extra_prod_days))
    )
    monthly_paid_days = (
        Decimal(str(present_days + paid_leave_holiday))
        + (Decimal(str(half_days)) * Decimal("0.5"))
    )

    salary_type = getattr(emp, "salary_type", "Monthly") or "Monthly"
    monthly_salary = Decimal(str(emp.basic_salary or 0))
    if salary_type == "Dihari":
        basis_days = Decimal("30")
        payable_days = active_days
    else:
        basis_days = Decimal(str(monthly_basis_days if monthly_basis_days > 0 else 26))
        payable_days = monthly_paid_days

    per_day_salary = (monthly_salary / basis_days) if (basis_days > 0 and monthly_salary > 0) else Decimal("0")
    daily_wage_rate = round(per_day_salary, 2)
    earned_basic = round(per_day_salary * payable_days, 2)

    ot_hours = sum((Decimal(str(a.overtime_hours or 0)) for a in att_list), Decimal("0"))
    ot_rate = Decimal(str(emp.overtime_rate or 0))
    overtime_amt = round(ot_hours * ot_rate, 2)

    prod_qty = sum((Decimal(str(p.quantity or 0)) for p in prod_list), Decimal("0"))
    prod_amt = round(sum((Decimal(str(p.total_amount or 0)) for p in prod_list), Decimal("0")), 2)

    dept_name = (emp.department.name if emp.department else "").lower()
    incentive_amt = round(prod_amt * Decimal("0.1562"), 2) if "cycle press" in dept_name else Decimal("0")

    bonus_amt = round(Decimal(str(bonus_amt or 0)), 2)
    adv_amt = round(Decimal(str(adv_amt or 0)), 2)
    ded_amt = round(Decimal(str(ded_amt or 0)), 2)

    gross = round(earned_basic + prod_amt + incentive_amt + overtime_amt, 2)
    pf_amt = round((gross * Decimal(str(emp.pf_percent or 0))) / Decimal("100"))
    esi_amt = round((gross * Decimal(str(emp.esi_percent or 0))) / Decimal("100"))
    net_salary = max(round((gross + bonus_amt) - (adv_amt + ded_amt + pf_amt + esi_amt)), Decimal("0"))

    return {
        "salary_type": salary_type,
        "basis_days": int(basis_days),
        "monthly_salary": monthly_salary,
        "daily_wage_rate": daily_wage_rate,
        "present_days": present_days,
        "half_days": half_days,
        "holiday_days": holiday_days,
        "cl_days": cl_days,
        "el_days": el_days,
        "lop_days": lop_days,
        "paid_leave_holiday": paid_leave_holiday,
        "active_days": active_days,
        "payable_days": payable_days,
        "earned_basic": earned_basic,
        "ot_hours": ot_hours,
        "ot_rate": ot_rate,
        "overtime_amt": overtime_amt,
        "prod_qty": prod_qty,
        "prod_amt": prod_amt,
        "incentive_amt": incentive_amt,
        "bonus_amt": bonus_amt,
        "adv_amt": adv_amt,
        "ded_amt": ded_amt,
        "pf_amt": pf_amt,
        "esi_amt": esi_amt,
        "net_salary": net_salary,
    }


def recalculate_employee_salaries(emp):
    try:
        months = Production.objects.filter(employee=emp).values_list('date__year', 'date__month').distinct()
        for year, month in months:
            attendances = Attendance.objects.filter(employee=emp, date__year=year, date__month=month)
            productions = Production.objects.filter(employee=emp, date__year=year, date__month=month)
            bonus_amt = Bonus.objects.filter(employee=emp, date__year=year, date__month=month).aggregate(tot=Sum('amount'))['tot'] or Decimal('0')
            adv_amt = Advance.objects.filter(employee=emp, date__year=year, date__month=month).aggregate(tot=Sum('amount'))['tot'] or Decimal('0')
            ded_amt = Deduction.objects.filter(employee=emp, date__year=year, date__month=month).aggregate(tot=Sum('amount'))['tot'] or Decimal('0')

            m = _compute_salary_metrics(emp, attendances, productions, bonus_amt, adv_amt, ded_amt)
            Salary.objects.update_or_create(
                employee=emp,
                month=month,
                year=year,
                defaults={
                    'basic_salary': m['earned_basic'],
                    'overtime_amount': m['overtime_amt'],
                    'production_amount': m['prod_amt'],
                    'incentive_amount': m['incentive_amt'],
                    'bonus': m['bonus_amt'],
                    'advance': m['adv_amt'],
                    'deduction': m['ded_amt'],
                    'pf_amount': m['pf_amt'],
                    'esi_amount': m['esi_amt'],
                    'net_salary': m['net_salary'],
                }
            )
    except Exception as err:
        print('Error in recalculate_employee_salaries:', err)

@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def salary_list(request):
    today = datetime.date.today()
    sync_all_cycletyre_entries()

    if request.method == "POST":
        month = int(request.data.get("month", today.month))
        year = int(request.data.get("year", today.year))
        emp_id = request.data.get("employee")

        employees = Employee.objects.filter(status="Active").select_related("department")
        if emp_id:
            employees = employees.filter(pk=emp_id)

        basis_days = int(request.data.get("basis_days", 26))
        _, days_in_month = monthrange(year, month)
        if basis_days <= 0:
            basis_days = days_in_month
            
        generated_salaries = []

        with transaction.atomic():
            for emp in employees:
                attendances = Attendance.objects.filter(
                    employee=emp, date__year=year, date__month=month
                )
                productions = Production.objects.filter(
                    employee=emp, date__year=year, date__month=month
                )
                bonus_amt = Bonus.objects.filter(
                    employee=emp, date__year=year, date__month=month
                ).aggregate(tot=Sum("amount"))["tot"] or Decimal("0")
                adv_amt = Advance.objects.filter(
                    employee=emp, date__year=year, date__month=month
                ).aggregate(tot=Sum("amount"))["tot"] or Decimal("0")
                ded_amt = Deduction.objects.filter(
                    employee=emp, date__year=year, date__month=month
                ).aggregate(tot=Sum("amount"))["tot"] or Decimal("0")

                m = _compute_salary_metrics(
                    emp, attendances, productions, bonus_amt, adv_amt, ded_amt,
                    monthly_basis_days=basis_days
                )

                sal, created = Salary.objects.update_or_create(
                    employee=emp,
                    month=month,
                    year=year,
                    defaults={
                        "basic_salary": m["earned_basic"],
                        "overtime_amount": m["overtime_amt"],
                        "production_amount": m["prod_amt"],
                        "incentive_amount": m["incentive_amt"],
                        "bonus": m["bonus_amt"],
                        "advance": m["adv_amt"],
                        "deduction": m["ded_amt"],
                        "pf_amount": m["pf_amt"],
                        "esi_amount": m["esi_amt"],
                        "net_salary": m["net_salary"],
                    }
                )
                generated_salaries.append(sal)

        return Response(SalarySerializer(generated_salaries, many=True).data, status=status.HTTP_201_CREATED)

    month = int(request.query_params.get("month", today.month))
    year = int(request.query_params.get("year", today.year))

    salaries = Salary.objects.select_related("employee", "employee__department").filter(month=month, year=year)
    totals = salaries.aggregate(
        total_payout=Sum("net_salary"),
        total_basic=Sum("basic_salary"),
        total_production=Sum("production_amount"),
        total_overtime=Sum("overtime_amount"),
    )

    return Response({
        "month": month,
        "year": year,
        "salaries": SalarySerializer(salaries, many=True).data,
        "totals": {
            "total_payout": str(totals["total_payout"] or 0),
            "total_basic": str(totals["total_basic"] or 0),
            "total_production": str(totals["total_production"] or 0),
            "total_overtime": str(totals["total_overtime"] or 0),
        }
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def salary_slip(request, pk):
    sal = get_object_or_404(Salary.objects.select_related("employee", "employee__department"), pk=pk)
    emp = sal.employee
    _, days_in_month = monthrange(sal.year, sal.month)

    attendances = Attendance.objects.filter(
        employee=emp, date__year=sal.year, date__month=sal.month
    ).order_by("date")

    present_days = attendances.filter(status="Present").count()
    half_days = attendances.filter(status="Half Day").count()
    absent_days = attendances.filter(status="Absent").count()
    cl_days = attendances.filter(leave_type="CL").count()
    el_days = attendances.filter(leave_type="EL").count()
    lop_days = attendances.filter(leave_type="LOP").count()
    holiday_days = attendances.filter(status="Holiday").count()
    week_off_days = attendances.filter(status="Week Off").count()
    total_overtime_hours = sum(float(a.overtime_hours or 0) for a in attendances)

    # Date-wise attendance list
    attendance_detail = []
    for a in attendances:
        attendance_detail.append({
            "date": str(a.date),
            "day": a.date.strftime("%d"),
            "weekday": a.date.strftime("%a"),
            "status": a.status,
            "leave_type": a.leave_type,
            "working_hours": float(a.working_hours or 0),
            "overtime_hours": float(a.overtime_hours or 0),
        })

    # Production records for this month
    from hrms.models import Production
    import re
    sync_all_cycletyre_entries()
    productions = Production.objects.filter(
        employee=emp, date__year=sal.year, date__month=sal.month
    ).order_by("date")

    prod_dates = list(productions.values_list("date", flat=True))
    att_present_dates = set([a.date for a in attendances if a.status in ["Present", "Holiday", "Half Day"]])
    all_active_dates = att_present_dates.union(set(prod_dates))
    
    # Recalculate absent days: days_in_month - all_active_dates - week_off_days
    # But wait, what if they were marked 'Absent' on a day they produced? Let's simply count the days they have NO activity and NO week off.
    # Actually, a simpler way is just: any date with "Absent" mark that is NOT in prod_dates.
    absent_dates = set([a.date for a in attendances if a.status == "Absent"])
    real_absent_days = len(absent_dates - set(prod_dates))

    production_detail = []
    for p in productions:
        clean_name = re.sub(r'\s*\[.*?kg\]', '', p.product_name)
        production_detail.append({
            "date": str(p.date),
            "day": p.date.strftime("%d"),
            "weekday": p.date.strftime("%a"),
            "product_name": clean_name,
            "quantity": float(p.quantity),
            "rate": float(p.rate),
            "total_amount": float(p.total_amount),
            "remarks": p.remarks or "",
        })

    metrics = _compute_salary_metrics(emp, attendances, productions)

    return Response({
        "salary": SalarySerializer(sal).data,
        "employee": EmployeeSerializer(emp).data,
        "attendance_summary": {
            "days_in_month": days_in_month,
            "salary_type": metrics["salary_type"],
            "basis_days": metrics["basis_days"],
            "daily_wage_rate": float(metrics["daily_wage_rate"]),
            "present_days": present_days,
            "half_days": half_days,
            "absent_days": real_absent_days,
            "holiday_days": holiday_days,
            "cl_days": cl_days,
            "el_days": el_days,
            "lop_days": lop_days,
            "week_off_days": week_off_days,
            "total_worked_days": float(metrics["payable_days"]),
            "total_active_days": float(metrics["active_days"]),
            "total_overtime_hours": total_overtime_hours,
        },
        "attendance_detail": attendance_detail,
        "production_detail": production_detail,
    })

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def monthly_attendance_register(request):
    import datetime
    from calendar import monthrange
    today = datetime.date.today()
    month_str = request.query_params.get("month", f"{today.year}-{today.month:02d}")
    try:
        year = int(str(month_str).split("-")[0])
        month = int(str(month_str).split("-")[1])
    except:
        year = today.year
        month = today.month
        
    dept_id = request.query_params.get("department")

    _, days_in_month = monthrange(year, month)

    emp_qs = Employee.objects.filter(status="Active").select_related("department")
    if dept_id:
        emp_qs = emp_qs.filter(department_id=dept_id)

    att_qs = Attendance.objects.filter(
        date__year=year, date__month=month,
        employee__in=emp_qs
    )

    employees_data = [
        {
            "id": emp.id,
            "name": emp.name,
            "employee_code": emp.employee_code,
        }
        for emp in emp_qs
    ]

    attendance_data = [
        {
            "employee_id": a.employee_id,
            "date": str(a.date),
            "status": a.status,
            "leave_type": a.leave_type,
            "overtime_hours": float(a.overtime_hours or 0)
        }
        for a in att_qs
    ]

    return Response({
        "month": month,
        "year": year,
        "days_in_month": days_in_month,
        "employees": employees_data,
        "attendance": attendance_data,
    })
import datetime
from django.db.models import Q
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from .models import Employee, Attendance
from .serializers import EmployeeSerializer, AttendanceSerializer

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def attendance_monthly_data(request):
    """
    Expected by frontend: /hrms/attendance/monthly/?month=YYYY-MM&department_id=1
    """
    month_str = request.query_params.get("month") # YYYY-MM
    dept_id = request.query_params.get("department_id")

    if not month_str:
        return Response({"employees": [], "attendance": []})

    y, m = month_str.split('-')
    
    emp_qs = Employee.objects.filter(status="Active")
    if dept_id and str(dept_id).strip():
        emp_qs = emp_qs.filter(department_id=dept_id)

    att_qs = Attendance.objects.filter(
        date__year=y, date__month=m, employee__in=emp_qs
    )

    from hrms.models import Production
    active_days_map = {}
    for emp in emp_qs:
        emp_att = [a for a in att_qs if a.employee_id == emp.id]
        att_present_dates = set([a.date for a in emp_att if a.status in ["Present", "Holiday", "Half Day"]])
        emp_prod_dates = set(Production.objects.filter(employee=emp, date__year=y, date__month=m).values_list("date", flat=True))
        active_days_map[emp.id] = len(att_present_dates.union(emp_prod_dates))

    return Response({
        "employees": EmployeeSerializer(emp_qs, many=True).data,
        "attendance": AttendanceSerializer(att_qs, many=True).data,
        "active_days_map": active_days_map
    })

from django.db import transaction
from decimal import Decimal

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def bulk_attendance_any(request):
    entries = request.data.get("entries", [])
    created_count = 0
    with transaction.atomic():
        for entry in entries:
            emp_id = entry.get("employee_id")
            date_val = entry.get("date")
            if not emp_id or not date_val: continue
            
            att_status = entry.get("status", "Present")
            wh = Decimal(str(entry.get("working_hours", 0)))
            ot = Decimal(str(entry.get("overtime_hours", 0)))
            leave_type = entry.get("leave_type", "")
            
            # Leave Balance adjustment
            year = int(str(date_val).split('-')[0])
            att_obj = Attendance.objects.filter(employee_id=emp_id, date=date_val).first()
            old_leave_type = att_obj.leave_type if att_obj else ""
            
            if old_leave_type != leave_type:
                lb, _ = LeaveBalance.objects.get_or_create(employee_id=emp_id, year=year)
                if old_leave_type == "CL": lb.cl_balance += 1
                elif old_leave_type == "EL": lb.el_balance += 1
                if leave_type == "CL": lb.cl_balance -= 1
                elif leave_type == "EL": lb.el_balance -= 1
                lb.save()
            
            Attendance.objects.update_or_create(
                employee_id=emp_id,
                date=date_val,
                defaults={
                    "status": att_status,
                    "working_hours": wh,
                    "overtime_hours": ot,
                    "leave_type": leave_type,
                    "created_by": request.user,
                }
            )
            created_count += 1
            
    return Response({"ok": True, "count": created_count})


# ============================================================
# Worker Item Rates
# ============================================================

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def item_rates_list(request):
    """GET /api/hrms/item-rates/?employee_id=<id>  — list rates for an employee"""
    from .models import WorkerItemRate
    emp_id = request.query_params.get("employee_id")
    if not emp_id:
        return Response({"error": "employee_id required"}, status=400)
    rates = WorkerItemRate.objects.filter(employee_id=emp_id).order_by("product_name")
    data = [
        {
            "id": r.id,
            "product_name": r.product_name,
            "rate": str(r.rate),
            "updated_at": r.updated_at.strftime("%d %b %Y"),
        }
        for r in rates
    ]
    return Response(data)


@api_view(["PATCH"])
@permission_classes([IsAuthenticated])
def item_rate_detail(request, pk):
    """PATCH /api/hrms/item-rates/<pk>/  — update a single rate"""
    from .models import WorkerItemRate, Production
    import re
    try:
        r = WorkerItemRate.objects.get(pk=pk)
    except WorkerItemRate.DoesNotExist:
        return Response({"error": "Not found"}, status=404)
    new_rate = request.data.get("rate")
    if new_rate is None:
        return Response({"error": "rate required"}, status=400)
    
    try:
        new_rate_dec = Decimal(str(new_rate))
    except Exception:
        return Response({"error": "invalid rate"}, status=400)
        
    r.rate = new_rate_dec
    r.save()
    
    emp = r.employee
    raw_name = str(r.product_name)
    clean_n = re.sub(r'\s*\[.*?kg\]', '', raw_name, flags=re.IGNORECASE).strip()
    
    prods = Production.objects.filter(employee=emp)
    updated_prods = 0
    for p in prods:
        p_clean = re.sub(r'\s*\[.*?kg\]', '', str(p.product_name), flags=re.IGNORECASE).strip()
        if p.product_name.lower() == raw_name.lower() or p_clean.lower() == clean_n.lower():
            p.rate = new_rate_dec
            p.total_amount = p.quantity * new_rate_dec
            p.save()
            updated_prods += 1
            
    recalculate_employee_salaries(emp)
    
    return Response({"ok": True, "rate": str(r.rate), "updated_productions": updated_prods})

@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
def leave_balance_detail(request, pk):
    emp = get_object_or_404(Employee, pk=pk)
    year = int(request.query_params.get("year", datetime.date.today().year))
    lb, _ = LeaveBalance.objects.get_or_create(
        employee=emp, year=year,
        defaults={"cl_balance": 7, "el_balance": 13}
    )
    if request.method == "PATCH":
        cl = request.data.get("cl_balance")
        el = request.data.get("el_balance")
        if cl is not None:
            lb.cl_balance = int(cl)
        if el is not None:
            lb.el_balance = int(el)
        lb.save()
    return Response({
        "id": lb.id,
        "employee_id": emp.id,
        "year": lb.year,
        "cl_balance": lb.cl_balance,
        "el_balance": lb.el_balance,
    })


# ==============================================================================
# Cycle Press Production Excel Export (Exact Matrix Format)
# ==============================================================================
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def export_cycle_press_production_excel(request):
    """
    Exports Cycle Press production for a selected month matching the matrix format
    of CY-TYRE PRODUCTION COMPANY EMP ONLY final.xlsx:
    - One sheet per worker
    - Matrix columns: Tyre Names (Grade A, Grade B)
    - Days 1 to 31
    - Bottom summary block: Sum row, repeated tyre headers, A/B, PRODUCTION (=A+B),
      RATE (per 100 pcs), TOTAL (=Rate*Production/100), TOTAL EARING
    - Incentive block: 15.62% FIX INCENTIVE, TOTAL PRODUCTION EARING, GRAND TOTAL
    """
    import calendar
    import re
    from io import BytesIO
    from django.http import HttpResponse
    import openpyxl
    from openpyxl.styles import Font, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    from cycletyres.models import CycleTyreEntry
    from hrms.models import Employee, WorkerItemRate, Production

    today = datetime.date.today()
    month_param = request.query_params.get("month") or request.GET.get("month")
    year_param = request.query_params.get("year") or request.GET.get("year")

    target_year = today.year
    target_month = today.month

    if month_param and "-" in str(month_param):
        try:
            parts = str(month_param).strip().split("-")
            target_year = int(parts[0])
            target_month = int(parts[1])
        except Exception:
            pass
    else:
        if year_param and str(year_param).isdigit():
            target_year = int(year_param)
        if month_param and str(month_param).isdigit():
            target_month = int(month_param)

    # Sync any newly recorded cycle tyre curing entries
    sync_all_cycletyre_entries()

    _, num_days = calendar.monthrange(target_year, target_month)

    # Find all cycle press workers who have entries or productions in this month
    e1 = list(CycleTyreEntry.objects.filter(
        date__year=target_year,
        date__month=target_month,
        linked_employee_id__gt=0
    ).values_list('linked_employee_id', flat=True).distinct())

    e2 = list(Production.objects.filter(
        date__year=target_year,
        date__month=target_month
    ).filter(
        Q(employee__department__name__icontains="Press") | Q(employee__department_id=5)
    ).values_list('employee_id', flat=True).distinct())

    all_emp_ids = sorted(list(set(e1 + e2)))
    employees = list(Employee.objects.filter(id__in=all_emp_ids).order_by("name"))

    if not employees:
        employees = list(Employee.objects.filter(
            Q(department__name__icontains="Press") | Q(department_id=5),
            status="Active"
        ).order_by("name"))

    wb = openpyxl.Workbook()
    default_sheet = wb.active

    thin_border = Border(
        left=Side(style='thin', color='000000'),
        right=Side(style='thin', color='000000'),
        top=Side(style='thin', color='000000'),
        bottom=Side(style='thin', color='000000')
    )
    font_title = Font(name='Calibri', size=18, bold=True)
    font_header = Font(name='Calibri', size=13, bold=True)
    font_sub = Font(name='Calibri', size=13, bold=True)
    font_data = Font(name='Calibri', size=11, bold=False)
    font_total = Font(name='Calibri', size=14, bold=True)
    align_center = Alignment(horizontal='center', vertical='center')

    for emp in employees:
        entries = CycleTyreEntry.objects.filter(
            linked_employee_id=emp.id,
            date__year=target_year,
            date__month=target_month
        ).order_by('date')

        tyre_data = {}
        if entries.exists():
            for e in entries:
                t_name = re.sub(r'\s*\[.*?kg\]', '', str(e.tyre_item), flags=re.IGNORECASE).strip()
                if not t_name:
                    t_name = str(e.tyre_item)
                if t_name not in tyre_data:
                    tyre_data[t_name] = {d: {'A': 0, 'B': 0} for d in range(1, num_days + 1)}
                tyre_data[t_name][e.date.day]['A'] += (e.first_grade or 0)
                tyre_data[t_name][e.date.day]['B'] += (e.second_grade or 0)
        else:
            prods = Production.objects.filter(
                employee=emp,
                date__year=target_year,
                date__month=target_month
            ).order_by('date')
            for p in prods:
                t_name = re.sub(r'\s*\[.*?kg\]', '', p.product_name, flags=re.IGNORECASE).strip()
                if not t_name:
                    t_name = str(p.product_name)
                if t_name not in tyre_data:
                    tyre_data[t_name] = {d: {'A': 0, 'B': 0} for d in range(1, num_days + 1)}
                tyre_data[t_name][p.date.day]['A'] += int(p.quantity or 0)

        tyre_list = sorted(list(tyre_data.keys()))
        if not tyre_list:
            continue

        K = len(tyre_list)
        raw_name = re.sub(r'[\\/*?:\[\]]', '', emp.name).strip().upper()[:28] or f"EMP_{emp.id}"
        sheet_title = raw_name
        counter = 1
        while sheet_title in wb.sheetnames:
            sheet_title = f"{raw_name[:25]}_{counter}"
            counter += 1

        ws = wb.create_sheet(title=sheet_title)
        ws.views.sheetView[0].showGridLines = True

        # Row 1: Employee Name
        mid_col = max(2, (2 * K + 1) // 2)
        end_col = min(2 * K + 1, mid_col + 4)
        ws.merge_cells(start_row=1, start_column=mid_col, end_row=1, end_column=end_col)
        c_emp = ws.cell(1, mid_col, emp.name.upper())
        c_emp.font = font_title
        c_emp.alignment = align_center

        # Row 2: DATE and Tyre Names
        c_date = ws.cell(2, 1, 'DATE')
        c_date.font = font_header
        c_date.alignment = align_center
        c_date.border = thin_border

        for i, t_name in enumerate(tyre_list):
            c_a = 2 + 2 * i
            c_b = 3 + 2 * i
            ws.merge_cells(start_row=2, start_column=c_a, end_row=2, end_column=c_b)
            cell = ws.cell(2, c_a, t_name)
            cell.font = font_header
            cell.alignment = align_center
            cell.border = thin_border
            ws.cell(2, c_b).border = thin_border

        # Row 3: A and B
        ws.cell(3, 1).border = thin_border
        for i in range(K):
            c_a = 2 + 2 * i
            c_b = 3 + 2 * i
            ca = ws.cell(3, c_a, 'A')
            ca.font = font_sub
            ca.alignment = align_center
            ca.border = thin_border
            cb = ws.cell(3, c_b, 'B')
            cb.font = font_sub
            cb.alignment = align_center
            cb.border = thin_border

        # Rows 4 to (3 + num_days): Days 1 to num_days
        for d in range(1, num_days + 1):
            r = 3 + d
            c_d = ws.cell(r, 1, d)
            c_d.font = font_data
            c_d.alignment = align_center
            c_d.border = thin_border

            for i, t_name in enumerate(tyre_list):
                c_a = 2 + 2 * i
                c_b = 3 + 2 * i
                q_a = tyre_data[t_name][d]['A']
                q_b = tyre_data[t_name][d]['B']

                cell_a = ws.cell(r, c_a, q_a if q_a > 0 else None)
                cell_a.font = font_data
                cell_a.alignment = align_center
                cell_a.border = thin_border

                cell_b = ws.cell(r, c_b, q_b if q_b > 0 else None)
                cell_b.font = font_data
                cell_b.alignment = align_center
                cell_b.border = thin_border

        # Sum Row
        sum_row = 4 + num_days
        c_sum_lbl = ws.cell(sum_row, 1, '')
        c_sum_lbl.border = thin_border
        for c in range(2, 2 * K + 2):
            col_letter = get_column_letter(c)
            cell_sum = ws.cell(sum_row, c, f'=SUM({col_letter}4:{col_letter}{sum_row - 1})')
            cell_sum.font = font_data
            cell_sum.alignment = align_center
            cell_sum.border = thin_border

        # Repeat Tyre Name Row
        tyre_repeat_row = sum_row + 1
        for i, t_name in enumerate(tyre_list):
            c_a = 2 + 2 * i
            c_b = 3 + 2 * i
            ws.merge_cells(start_row=tyre_repeat_row, start_column=c_a, end_row=tyre_repeat_row, end_column=c_b)
            cell = ws.cell(tyre_repeat_row, c_a, t_name)
            cell.font = font_header
            cell.alignment = align_center
            cell.border = thin_border
            ws.cell(tyre_repeat_row, c_b).border = thin_border

        # Repeat A/B Row
        ab_repeat_row = tyre_repeat_row + 1
        for i in range(K):
            c_a = 2 + 2 * i
            c_b = 3 + 2 * i
            ca = ws.cell(ab_repeat_row, c_a, 'A')
            ca.font = font_sub
            ca.alignment = align_center
            ca.border = thin_border
            cb = ws.cell(ab_repeat_row, c_b, 'B')
            cb.font = font_sub
            cb.alignment = align_center
            cb.border = thin_border

        # PRODUCTION Row
        prod_row = ab_repeat_row + 1
        c_prod_lbl = ws.cell(prod_row, 1, 'PRODUCTION')
        c_prod_lbl.font = font_header
        c_prod_lbl.alignment = align_center
        c_prod_lbl.border = thin_border

        total_earning_col = 2 * K + 2
        c_te = ws.cell(prod_row, total_earning_col, 'TOTAL EARING')
        c_te.font = font_header
        c_te.alignment = align_center
        c_te.border = thin_border

        for i in range(K):
            c_a = 2 + 2 * i
            c_b = 3 + 2 * i
            col_a_let = get_column_letter(c_a)
            col_b_let = get_column_letter(c_b)
            ws.merge_cells(start_row=prod_row, start_column=c_a, end_row=prod_row, end_column=c_b)
            cell = ws.cell(prod_row, c_a, f'={col_a_let}{sum_row}+{col_b_let}{sum_row}')
            cell.font = font_total
            cell.alignment = align_center
            cell.border = thin_border
            ws.cell(prod_row, c_b).border = thin_border

        # RATE Row
        rate_row = prod_row + 1
        c_rate_lbl = ws.cell(rate_row, 1, 'RATE')
        c_rate_lbl.font = font_header
        c_rate_lbl.alignment = align_center
        c_rate_lbl.border = thin_border

        for i, t_name in enumerate(tyre_list):
            c_a = 2 + 2 * i
            c_b = 3 + 2 * i
            # Find rate in WorkerItemRate
            r_obj = WorkerItemRate.objects.filter(employee=emp, product_name__iexact=t_name).first()
            if not r_obj:
                r_obj = WorkerItemRate.objects.filter(employee=emp, product_name__icontains=t_name).first()
            if not r_obj:
                for wir in WorkerItemRate.objects.filter(employee=emp):
                    clean_wir = re.sub(r'\s*\[.*?kg\]', '', wir.product_name, flags=re.IGNORECASE).strip().lower()
                    clean_t = t_name.lower()
                    if clean_wir == clean_t or clean_wir in clean_t or clean_t in clean_wir:
                        r_obj = wir
                        break

            if not r_obj or not r_obj.rate:
                p_obj = Production.objects.filter(employee=emp, product_name__iexact=t_name).exclude(rate=0).first()
                if not p_obj:
                    p_obj = Production.objects.filter(employee=emp, product_name__icontains=t_name).exclude(rate=0).first()
                rate_val = float(p_obj.rate) if p_obj and p_obj.rate else 0.0
            else:
                rate_val = float(r_obj.rate)

            rate_100 = round(rate_val * 100, 2)
            ws.merge_cells(start_row=rate_row, start_column=c_a, end_row=rate_row, end_column=c_b)
            cell = ws.cell(rate_row, c_a, rate_100)
            cell.font = font_total
            cell.alignment = align_center
            cell.border = thin_border
            cell.number_format = '#,##0.00'
            ws.cell(rate_row, c_b).border = thin_border

        # TOTAL Row
        tot_row = rate_row + 1
        c_tot_lbl = ws.cell(tot_row, 1, 'TOTAL')
        c_tot_lbl.font = font_header
        c_tot_lbl.alignment = align_center
        c_tot_lbl.border = thin_border

        sum_formula_parts = []
        for i in range(K):
            c_a = 2 + 2 * i
            c_b = 3 + 2 * i
            col_let = get_column_letter(c_a)
            ws.merge_cells(start_row=tot_row, start_column=c_a, end_row=tot_row, end_column=c_b)
            cell = ws.cell(tot_row, c_a, f'={col_let}{rate_row}*{col_let}{prod_row}/100')
            cell.font = font_total
            cell.alignment = align_center
            cell.border = thin_border
            cell.number_format = '#,##0.00'
            ws.cell(tot_row, c_b).border = thin_border
            sum_formula_parts.append(f'{col_let}{tot_row}')

        te_col_let = get_column_letter(total_earning_col)
        cell_tot_earning = ws.cell(tot_row, total_earning_col, '=' + '+'.join(sum_formula_parts))
        cell_tot_earning.font = font_total
        cell_tot_earning.alignment = align_center
        cell_tot_earning.border = thin_border
        cell_tot_earning.number_format = '#,##0.00'

        # Incentive Block
        inc_row = tot_row + 5
        lbl_col_1 = max(2, 2 * K - 3)
        lbl_col_2 = lbl_col_1 + 1
        amt_col = total_earning_col - 1
        amt_col_let = get_column_letter(amt_col)

        ws.cell(inc_row, lbl_col_1, '15.62% FIX').font = font_header
        ws.cell(inc_row, lbl_col_2, 'INCENTIVE ').font = font_header
        c_inc = ws.cell(inc_row, amt_col, f'={te_col_let}{tot_row}*15.62%')
        c_inc.font = font_total
        c_inc.number_format = '#,##0.00'
        c_inc.alignment = align_center

        prod_earn_row = inc_row + 1
        ws.cell(prod_earn_row, lbl_col_2, 'TOTAL PRODUCTION EARING ').font = font_header
        c_pe = ws.cell(prod_earn_row, amt_col, f'={te_col_let}{tot_row}')
        c_pe.font = font_total
        c_pe.number_format = '#,##0.00'
        c_pe.alignment = align_center

        grand_row = prod_earn_row + 1
        ws.cell(grand_row, lbl_col_2, 'GRAND TOTAL').font = font_title
        c_gt = ws.cell(grand_row, amt_col, f'={amt_col_let}{prod_earn_row}+{amt_col_let}{inc_row}')
        c_gt.font = font_title
        c_gt.number_format = '#,##0.00'
        c_gt.alignment = align_center

        # Column dimensions
        ws.column_dimensions['A'].width = 16
        for c in range(2, 2 * K + 2):
            ws.column_dimensions[get_column_letter(c)].width = 14
        ws.column_dimensions[te_col_let].width = 18

    if len(wb.sheetnames) > 1 and default_sheet.title in wb.sheetnames:
        wb.remove(default_sheet)

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    filename = f"CY-TYRE_PRODUCTION_COMPANY_EMP_{target_year}_{target_month:02d}.xlsx"
    response = HttpResponse(
        buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def _parse_target_year_month(request):
    """Parse YYYY-MM or year/month query parameters, defaulting to today."""
    today = datetime.date.today()
    month_param = request.query_params.get("month") or request.GET.get("month")
    year_param = request.query_params.get("year") or request.GET.get("year")

    target_year = today.year
    target_month = today.month

    if month_param and "-" in str(month_param):
        try:
            parts = str(month_param).strip().split("-")
            target_year = int(parts[0])
            target_month = int(parts[1])
        except Exception:
            pass
    else:
        if year_param and str(year_param).isdigit():
            target_year = int(year_param)
        if month_param and str(month_param).isdigit():
            target_month = int(month_param)

    if not (1 <= target_month <= 12):
        target_month = today.month
    return target_year, target_month


def _safe_excel_sheet_name(raw_name, existing_names):
    """Return a valid, unique Excel worksheet title (<=31 chars)."""
    cleaned = re.sub(r'[\\/*?:\[\]]', '', str(raw_name or "Sheet")).strip() or "Department"
    base = cleaned[:31]
    candidate = base
    idx = 1
    while candidate in existing_names:
        suffix = f"_{idx}"
        candidate = f"{cleaned[:31 - len(suffix)]}{suffix}"
        idx += 1
    return candidate


def _compute_employee_month_row(emp, att_list, prod_list, sal_obj, bonus_sum, adv_sum, ded_sum):
    """Build normalized monthly metrics for one employee using saved Salary or live calculation."""
    m = _compute_salary_metrics(emp, att_list, prod_list, bonus_sum, adv_sum, ded_sum)

    if sal_obj is not None:
        earned_basic = Decimal(str(sal_obj.basic_salary or 0))
        overtime_amt = Decimal(str(sal_obj.overtime_amount or 0))
        prod_amt = Decimal(str(sal_obj.production_amount or 0))
        incentive_amt = Decimal(str(sal_obj.incentive_amount or 0))
        bonus_amt = Decimal(str(sal_obj.bonus or 0))
        adv_amt = Decimal(str(sal_obj.advance or 0))
        other_ded = Decimal(str(sal_obj.deduction or 0))
        pf_amt = Decimal(str(sal_obj.pf_amount or 0))
        esi_amt = Decimal(str(sal_obj.esi_amount or 0))
        net_salary = Decimal(str(sal_obj.net_salary or 0))
    else:
        earned_basic = m["earned_basic"]
        overtime_amt = m["overtime_amt"]
        prod_amt = m["prod_amt"]
        incentive_amt = m["incentive_amt"]
        bonus_amt = m["bonus_amt"]
        adv_amt = m["adv_amt"]
        other_ded = m["ded_amt"]
        pf_amt = m["pf_amt"]
        esi_amt = m["esi_amt"]
        net_salary = m["net_salary"]

    basis_label = "Dihari (÷30)" if m["salary_type"] == "Dihari" else "Monthly (÷26)"

    return {
        "employee": emp,
        "salary_type": m["salary_type"],
        "salary_basis_label": basis_label,
        "monthly_basic": float(m["monthly_salary"]),
        "daily_wage_rate": float(m["daily_wage_rate"]),
        "present_days": m["present_days"],
        "half_days": m["half_days"],
        "paid_leave_holiday": m["paid_leave_holiday"],
        "active_days": float(m["active_days"]),
        "worked_days": float(m["payable_days"]),
        "earned_basic": float(earned_basic),
        "prod_qty": float(m["prod_qty"]),
        "prod_amt": float(prod_amt),
        "incentive_amt": float(incentive_amt),
        "ot_hours": float(m["ot_hours"]),
        "ot_rate": float(m["ot_rate"]),
        "overtime_amt": float(overtime_amt),
        "bonus_amt": float(bonus_amt),
        "adv_amt": float(adv_amt),
        "other_ded_pf_esi": float(other_ded + pf_amt + esi_amt),
        "net_salary": float(net_salary),
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def export_monthly_data_excel(request):
    """
    Export full monthly HRMS workbook (.xlsx) for a selected month:
    - Sheet 1 ('All Departments'): Department-wise summary table + all departments
      grouped section-by-section with employee daily wages, total production, OT, and salary.
    - Sheet 2..N (one sheet per Department): Department employee totals + 1..31 day-wise
      attendance/wages, production qty, and OT hours register.
    """
    import calendar
    from collections import defaultdict
    from io import BytesIO
    from django.http import HttpResponse
    import openpyxl
    from openpyxl.styles import Font, Alignment, Border, Side, PatternFill
    from openpyxl.utils import get_column_letter

    target_year, target_month = _parse_target_year_month(request)
    _, num_days = calendar.monthrange(target_year, target_month)
    month_label = f"{calendar.month_name[target_month]} {target_year}"

    sync_all_cycletyre_entries()

    # Load all monthly records in bulk
    att_qs = Attendance.objects.filter(
        date__year=target_year, date__month=target_month
    ).select_related("employee")
    prod_qs = Production.objects.filter(
        date__year=target_year, date__month=target_month
    ).select_related("employee")
    sal_qs = Salary.objects.filter(month=target_month, year=target_year)

    att_by_emp = defaultdict(list)
    att_by_emp_day = {}
    active_emp_ids = set()
    for a in att_qs:
        att_by_emp[a.employee_id].append(a)
        att_by_emp_day[(a.employee_id, a.date.day)] = a
        active_emp_ids.add(a.employee_id)

    prod_by_emp = defaultdict(list)
    prod_qty_by_emp_day = defaultdict(float)
    for p in prod_qs:
        prod_by_emp[p.employee_id].append(p)
        prod_qty_by_emp_day[(p.employee_id, p.date.day)] += float(p.quantity or 0)
        active_emp_ids.add(p.employee_id)

    sal_by_emp = {s.employee_id: s for s in sal_qs}
    active_emp_ids.update(sal_by_emp.keys())

    bonus_by_emp = {
        r["employee_id"]: Decimal(str(r["tot"] or 0))
        for r in Bonus.objects.filter(date__year=target_year, date__month=target_month)
        .values("employee_id").annotate(tot=Sum("amount"))
    }
    adv_by_emp = {
        r["employee_id"]: Decimal(str(r["tot"] or 0))
        for r in Advance.objects.filter(date__year=target_year, date__month=target_month)
        .values("employee_id").annotate(tot=Sum("amount"))
    }
    ded_by_emp = {
        r["employee_id"]: Decimal(str(r["tot"] or 0))
        for r in Deduction.objects.filter(date__year=target_year, date__month=target_month)
        .values("employee_id").annotate(tot=Sum("amount"))
    }
    for d_map in (bonus_by_emp, adv_by_emp, ded_by_emp):
        active_emp_ids.update(d_map.keys())

    employees = list(
        Employee.objects.filter(
            Q(status="Active") | Q(id__in=active_emp_ids)
        ).select_related("department").order_by("department__name", "employee_code", "name")
    )

    dept_groups = defaultdict(list)
    for emp in employees:
        dept_name = emp.department.name if emp.department else "Unassigned"
        row = _compute_employee_month_row(
            emp,
            att_by_emp.get(emp.id, []),
            prod_by_emp.get(emp.id, []),
            sal_by_emp.get(emp.id),
            bonus_by_emp.get(emp.id, Decimal("0")),
            adv_by_emp.get(emp.id, Decimal("0")),
            ded_by_emp.get(emp.id, Decimal("0")),
        )
        dept_groups[dept_name].append(row)

    ordered_depts = sorted(k for k in dept_groups.keys() if k != "Unassigned")
    if "Unassigned" in dept_groups:
        ordered_depts.append("Unassigned")

    wb = openpyxl.Workbook()
    ws_all = wb.active
    ws_all.title = "All Departments"
    ws_all.views.sheetView[0].showGridLines = True

    # Shared styles
    thin = Side(style="thin", color="CBD5E1")
    med_dark = Side(style="medium", color="1E293B")
    border_cell = Border(left=thin, right=thin, top=thin, bottom=thin)
    border_total = Border(left=thin, right=thin, top=med_dark, bottom=med_dark)

    fill_title = PatternFill("solid", fgColor="0F172A")
    fill_dept_banner = PatternFill("solid", fgColor="1E3A8A")
    fill_header = PatternFill("solid", fgColor="E2E8F0")
    fill_subtotal = PatternFill("solid", fgColor="EFF6FF")
    fill_grand = PatternFill("solid", fgColor="DCFCE7")
    fill_zebra = PatternFill("solid", fgColor="F8FAFC")
    fill_sun = PatternFill("solid", fgColor="FEF2F2")

    font_title = Font(name="Calibri", size=15, bold=True, color="FFFFFF")
    font_sub = Font(name="Calibri", size=10, italic=True, color="475569")
    font_sec = Font(name="Calibri", size=12, bold=True, color="0F172A")
    font_dept = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    font_hdr = Font(name="Calibri", size=10, bold=True, color="0F172A")
    font_data = Font(name="Calibri", size=10, color="0F172A")
    font_bold = Font(name="Calibri", size=10, bold=True, color="0F172A")
    font_grand = Font(name="Calibri", size=11, bold=True, color="14532D")

    align_l = Alignment(horizontal="left", vertical="center")
    align_c = Alignment(horizontal="center", vertical="center")
    align_r = Alignment(horizontal="right", vertical="center")
    align_hdr = Alignment(horizontal="center", vertical="center", wrap_text=True)

    EMP_HEADERS = [
        "S.No", "Emp Code", "Employee Name", "Designation", "Emp Type", "Salary Basis",
        "Total Salary (₹)", "Daily Wage Rate (₹)",
        "Present", "Half Day", "CL+EL+Hol", "Active Days", "Payable Days",
        "Earned Wages (₹)", "Total Prod Qty", "Production Amt (₹)",
        "Incentive (₹)", "OT Hours", "OT Rate (₹/Hr)", "OT Amount (₹)",
        "Bonus (₹)", "Advance (₹)", "PF+ESI+Ded (₹)", "Net Salary (₹)",
    ]
    NUM_COLS = len(EMP_HEADERS)  # 24 (A..X)

    def write_emp_table_header(ws, row_idx):
        ws.row_dimensions[row_idx].height = 28
        for col_idx, title in enumerate(EMP_HEADERS, 1):
            cell = ws.cell(row_idx, col_idx, title)
            cell.font = font_hdr
            cell.fill = fill_header
            cell.alignment = align_hdr
            cell.border = border_cell

    def write_emp_row(ws, row_idx, seq_no, r, zebra=False):
        emp = r["employee"]
        vals = [
            seq_no,
            emp.employee_code,
            emp.name,
            emp.designation or "-",
            emp.employee_type,
            r["salary_basis_label"],
            r["monthly_basic"],
            r["daily_wage_rate"],
            r["present_days"],
            r["half_days"],
            r["paid_leave_holiday"],
            r["active_days"],
            r["worked_days"],
            r["earned_basic"],
            r["prod_qty"],
            r["prod_amt"],
            r["incentive_amt"],
            r["ot_hours"],
            r["ot_rate"],
            r["overtime_amt"],
            r["bonus_amt"],
            r["adv_amt"],
            r["other_ded_pf_esi"],
            r["net_salary"],
        ]
        ws.row_dimensions[row_idx].height = 20
        for col_idx, val in enumerate(vals, 1):
            cell = ws.cell(row_idx, col_idx, val)
            cell.font = font_bold if col_idx == 24 else font_data
            if zebra:
                cell.fill = fill_zebra
            cell.border = border_cell
            if col_idx in (1, 2, 5, 6):
                cell.alignment = align_c
            elif col_idx in (3, 4):
                cell.alignment = align_l
            else:
                cell.alignment = align_r
                if col_idx in (9, 10, 11):
                    cell.number_format = "#,##0"
                elif col_idx in (12, 13, 15, 18):
                    cell.number_format = "#,##0.##"
                else:
                    cell.number_format = "#,##0.00"

    # Columns in EMP_HEADERS that should be summed in subtotals / grand totals
    SUM_EMP_COLS = {9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 20, 21, 22, 23, 24}

    def write_emp_sum_row(ws, row_idx, label, start_row, end_row, is_grand=False, subtotal_rows=None):
        ws.row_dimensions[row_idx].height = 22
        ws.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=8)
        lbl_cell = ws.cell(row_idx, 1, label)
        lbl_cell.font = font_grand if is_grand else font_bold
        lbl_cell.alignment = align_r
        for c in range(1, NUM_COLS + 1):
            cell = ws.cell(row_idx, c)
            cell.fill = fill_grand if is_grand else fill_subtotal
            cell.border = border_total
            if c in SUM_EMP_COLS:
                col_let = get_column_letter(c)
                if subtotal_rows:
                    cell.value = "=" + "+".join(f"{col_let}{sr}" for sr in subtotal_rows)
                else:
                    cell.value = f"=SUM({col_let}{start_row}:{col_let}{end_row})"
                cell.font = font_grand if is_grand else font_bold
                cell.alignment = align_r
                if c in (9, 10, 11):
                    cell.number_format = "#,##0"
                elif c in (12, 13, 15, 18):
                    cell.number_format = "#,##0.##"
                else:
                    cell.number_format = "#,##0.00"

    # =========================================================================
    # SHEET 1: ALL DEPARTMENTS (Summary + Separated Department Sections)
    # =========================================================================
    ws_all.merge_cells(start_row=1, start_column=1, end_row=1, end_column=NUM_COLS)
    t_cell = ws_all.cell(1, 1, f"RADHU INDUSTRIES — HRMS MONTHLY DATA ({month_label.upper()})")
    t_cell.font = font_title
    t_cell.fill = fill_title
    t_cell.alignment = align_c
    ws_all.row_dimensions[1].height = 30

    ws_all.merge_cells(start_row=2, start_column=1, end_row=2, end_column=NUM_COLS)
    s_cell = ws_all.cell(
        2, 1,
        f"All Departments: Daily Wages, Total Production, Overtime (OT) & Net Salary | Generated: {datetime.date.today().strftime('%d-%b-%Y')}"
    )
    s_cell.font = font_sub
    s_cell.alignment = align_c
    ws_all.row_dimensions[2].height = 18

    # Section 1: Department-Wise Summary Table (Rows 4 .. 4 + len(ordered_depts) + 2)
    ws_all.cell(4, 1, "1. DEPARTMENT-WISE SUMMARY").font = font_sec
    ws_all.row_dimensions[4].height = 22

    SUM_HEADERS = [
        "S.No", "Department", "Employees", "Worked Days",
        "Earned Daily Wages (₹)", "Total Prod Qty", "Production Amt (₹)",
        "Incentive (₹)", "OT Hours", "OT Amount (₹)",
        "Bonus (₹)", "Total Deductions (₹)", "Net Salary (₹)",
    ]
    sum_hdr_row = 5
    ws_all.row_dimensions[sum_hdr_row].height = 26
    for c_idx, h_title in enumerate(SUM_HEADERS, 1):
        c = ws_all.cell(sum_hdr_row, c_idx, h_title)
        c.font = font_hdr
        c.fill = fill_header
        c.alignment = align_hdr
        c.border = border_cell

    sum_first_row = 6
    sum_last_row = sum_first_row + max(len(ordered_depts), 1) - 1
    detail_start_row = (sum_last_row + 1) + 3 if ordered_depts else 9

    # Write Section 2 first starting at detail_start_row so we know exact subtotal rows
    ws_all.cell(detail_start_row - 1, 1, "2. ALL DEPARTMENTS — EMPLOYEE-WISE BREAKDOWN").font = font_sec
    ws_all.row_dimensions[detail_start_row - 1].height = 22

    cur_row = detail_start_row
    dept_subtotal_map = {}
    subtotal_rows_list = []

    for dept_name in ordered_depts:
        rows = dept_groups[dept_name]
        # Department Banner
        ws_all.merge_cells(start_row=cur_row, start_column=1, end_row=cur_row, end_column=NUM_COLS)
        b_cell = ws_all.cell(cur_row, 1, f"DEPARTMENT: {dept_name.upper()}  ({len(rows)} Employees)")
        b_cell.font = font_dept
        b_cell.fill = fill_dept_banner
        b_cell.alignment = align_l
        ws_all.row_dimensions[cur_row].height = 24
        cur_row += 1

        write_emp_table_header(ws_all, cur_row)
        cur_row += 1

        emp_start = cur_row
        for idx, r in enumerate(rows, 1):
            write_emp_row(ws_all, cur_row, idx, r, zebra=(idx % 2 == 0))
            cur_row += 1
        emp_end = cur_row - 1

        write_emp_sum_row(ws_all, cur_row, f"Subtotal — {dept_name}", emp_start, emp_end)
        dept_subtotal_map[dept_name] = cur_row
        subtotal_rows_list.append(cur_row)
        cur_row += 2  # Blank row between departments

    if subtotal_rows_list:
        write_emp_sum_row(
            ws_all, cur_row, "GRAND TOTAL (ALL DEPARTMENTS)",
            detail_start_row, cur_row - 1, is_grand=True, subtotal_rows=subtotal_rows_list
        )
    else:
        ws_all.cell(cur_row, 1, "No employee data found for this month.").font = font_sub

    # Populate Section 1 Summary Table referencing Section 2 Subtotal rows via Excel formulas
    if ordered_depts:
        for d_idx, dept_name in enumerate(ordered_depts, 1):
            sr = sum_first_row + d_idx - 1
            sub_r = dept_subtotal_map[dept_name]
            emp_cnt = len(dept_groups[dept_name])
            ws_all.row_dimensions[sr].height = 20

            row_formulas = [
                (1, d_idx, align_c, "0"),
                (2, dept_name, align_l, None),
                (3, emp_cnt, align_c, "#,##0"),
                (4, f"=M{sub_r}", align_r, "#,##0.##"),
                (5, f"=N{sub_r}", align_r, "#,##0.00"),
                (6, f"=O{sub_r}", align_r, "#,##0.##"),
                (7, f"=P{sub_r}", align_r, "#,##0.00"),
                (8, f"=Q{sub_r}", align_r, "#,##0.00"),
                (9, f"=R{sub_r}", align_r, "#,##0.##"),
                (10, f"=T{sub_r}", align_r, "#,##0.00"),
                (11, f"=U{sub_r}", align_r, "#,##0.00"),
                (12, f"=V{sub_r}+W{sub_r}", align_r, "#,##0.00"),
                (13, f"=X{sub_r}", align_r, "#,##0.00"),
            ]
            for c_idx, val, aln, num_fmt in row_formulas:
                cell = ws_all.cell(sr, c_idx, val)
                cell.font = font_bold if c_idx in (2, 13) else font_data
                if d_idx % 2 == 0:
                    cell.fill = fill_zebra
                cell.alignment = aln
                cell.border = border_cell
                if num_fmt:
                    cell.number_format = num_fmt

        gt_sum_row = sum_last_row + 1
        ws_all.row_dimensions[gt_sum_row].height = 22
        ws_all.merge_cells(start_row=gt_sum_row, start_column=1, end_row=gt_sum_row, end_column=2)
        gt_lbl = ws_all.cell(gt_sum_row, 1, "GRAND TOTAL")
        gt_lbl.font = font_grand
        gt_lbl.alignment = align_r
        for c_idx in range(1, 14):
            cell = ws_all.cell(gt_sum_row, c_idx)
            cell.fill = fill_grand
            cell.border = border_total
            if c_idx >= 3:
                col_let = get_column_letter(c_idx)
                cell.value = f"=SUM({col_let}{sum_first_row}:{col_let}{sum_last_row})"
                cell.font = font_grand
                cell.alignment = align_c if c_idx == 3 else align_r
                if c_idx == 3:
                    cell.number_format = "#,##0"
                elif c_idx in (4, 6, 9):
                    cell.number_format = "#,##0.##"
                else:
                    cell.number_format = "#,##0.00"

    ALL_COL_WIDTHS = {
        1: 7, 2: 12, 3: 24, 4: 18, 5: 12, 6: 15,
        7: 16, 8: 16, 9: 9, 10: 9, 11: 11, 12: 12, 13: 13,
        14: 18, 15: 14, 16: 17, 17: 14, 18: 11,
        19: 13, 20: 15, 21: 13, 22: 13, 23: 16, 24: 17,
    }
    for c_idx, width in ALL_COL_WIDTHS.items():
        ws_all.column_dimensions[get_column_letter(c_idx)].width = width
    ws_all.freeze_panes = "D6"

    # =========================================================================
    # SHEETS 2..N: INDIVIDUAL DEPARTMENT SHEETS (Summary + Day 1..31 Register)
    # =========================================================================
    ATT_CODE_MAP = {
        "Present": "P",
        "Absent": "A",
        "Half Day": "HD",
        "Holiday": "H",
        "Week Off": "WO",
    }

    for dept_name in ordered_depts:
        rows = dept_groups[dept_name]
        tab_title = _safe_excel_sheet_name(dept_name, set(wb.sheetnames))
        ws_d = wb.create_sheet(title=tab_title)
        ws_d.views.sheetView[0].showGridLines = True

        # Top Department Summary Block
        ws_d.merge_cells(start_row=1, start_column=1, end_row=1, end_column=NUM_COLS)
        dt_cell = ws_d.cell(1, 1, f"{dept_name.upper()} — MONTHLY REPORT ({month_label.upper()})")
        dt_cell.font = font_title
        dt_cell.fill = fill_title
        dt_cell.alignment = align_c
        ws_d.row_dimensions[1].height = 28

        write_emp_table_header(ws_d, 3)
        d_emp_start = 4
        r_cursor = d_emp_start
        for idx, r in enumerate(rows, 1):
            write_emp_row(ws_d, r_cursor, idx, r, zebra=(idx % 2 == 0))
            r_cursor += 1
        d_emp_end = r_cursor - 1
        write_emp_sum_row(ws_d, r_cursor, f"Department Total — {dept_name}", d_emp_start, d_emp_end, is_grand=True)

        # Day-Wise Daily Wages / Production / OT Register (Days 1..num_days)
        reg_title_row = r_cursor + 3
        total_reg_cols = 4 + num_days  # Code, Name, Metric, Day1..DayN, Total
        ws_d.cell(reg_title_row, 1, f"DAILY REGISTER (1–{num_days} {calendar.month_abbr[target_month].upper()}) — ATTENDANCE, PRODUCTION QTY & OT HOURS").font = font_sec
        ws_d.row_dimensions[reg_title_row].height = 22

        reg_hdr_row = reg_title_row + 1
        ws_d.row_dimensions[reg_hdr_row].height = 24
        for c_idx, lbl in enumerate(["Emp Code", "Employee Name", "Particulars"], 1):
            c = ws_d.cell(reg_hdr_row, c_idx, lbl)
            c.font = font_hdr
            c.fill = fill_header
            c.alignment = align_c
            c.border = border_cell

        for day_num in range(1, num_days + 1):
            c_idx = 3 + day_num
            wd = datetime.date(target_year, target_month, day_num).weekday()
            c = ws_d.cell(reg_hdr_row, c_idx, day_num)
            c.font = font_hdr
            c.fill = fill_sun if wd == 6 else fill_header
            c.alignment = align_c
            c.border = border_cell

        tot_col_idx = 4 + num_days
        c_tot_h = ws_d.cell(reg_hdr_row, tot_col_idx, "Total")
        c_tot_h.font = font_hdr
        c_tot_h.fill = fill_header
        c_tot_h.alignment = align_c
        c_tot_h.border = border_cell

        reg_cur = reg_hdr_row + 1
        first_day_let = get_column_letter(4)
        last_day_let = get_column_letter(3 + num_days)

        for r in rows:
            emp = r["employee"]
            daily_rate = r["daily_wage_rate"]
            # 3 rows per employee: Attendance/Wage, Production Qty, OT Hours
            metrics = ["Attendance", "Daily Wage (₹)", "Production Qty", "OT Hours"]
            start_m_row = reg_cur
            for m_offset, m_label in enumerate(metrics):
                m_row = start_m_row + m_offset
                ws_d.row_dimensions[m_row].height = 18
                ws_d.cell(m_row, 1, emp.employee_code if m_offset == 0 else "").alignment = align_c
                ws_d.cell(m_row, 2, emp.name if m_offset == 0 else "").alignment = align_l
                ws_d.cell(m_row, 3, m_label).alignment = align_l

                for c_idx in range(1, 4):
                    cell = ws_d.cell(m_row, c_idx)
                    cell.font = font_bold if (m_offset == 0 and c_idx in (1, 2)) else font_data
                    cell.border = border_cell

                for day_num in range(1, num_days + 1):
                    c_idx = 3 + day_num
                    wd = datetime.date(target_year, target_month, day_num).weekday()
                    att_obj = att_by_emp_day.get((emp.id, day_num))
                    cell = ws_d.cell(m_row, c_idx)
                    cell.font = font_data
                    cell.border = border_cell
                    if wd == 6:
                        cell.fill = fill_sun

                    if m_label == "Attendance":
                        cell.alignment = align_c
                        if att_obj:
                            code = att_obj.leave_type or ATT_CODE_MAP.get(att_obj.status, "")
                            cell.value = code
                    elif m_label == "Daily Wage (₹)":
                        cell.alignment = align_r
                        cell.number_format = "#,##0"
                        if daily_rate > 0:
                            q_day = prod_qty_by_emp_day.get((emp.id, day_num), 0)
                            if r["salary_type"] == "Dihari":
                                if att_obj and att_obj.status == "Present":
                                    cell.value = round(daily_rate, 2)
                                elif att_obj and att_obj.status == "Half Day":
                                    cell.value = round(daily_rate * 0.5, 2)
                                elif q_day > 0:
                                    cell.value = round(daily_rate, 2)
                            else:
                                if att_obj and (att_obj.status in ("Present", "Holiday") or att_obj.leave_type in ("CL", "EL")):
                                    cell.value = round(daily_rate, 2)
                                elif att_obj and att_obj.status == "Half Day":
                                    cell.value = round(daily_rate * 0.5, 2)
                    elif m_label == "Production Qty":
                        cell.alignment = align_r
                        cell.number_format = "#,##0.##"
                        q = prod_qty_by_emp_day.get((emp.id, day_num), 0)
                        if q > 0:
                            cell.value = q
                    elif m_label == "OT Hours":
                        cell.alignment = align_r
                        cell.number_format = "#,##0.##"
                        if att_obj and float(att_obj.overtime_hours or 0) > 0:
                            cell.value = float(att_obj.overtime_hours)

                tot_c = ws_d.cell(m_row, tot_col_idx)
                tot_c.font = font_bold
                tot_c.border = border_cell
                tot_c.fill = fill_subtotal
                if m_label == "Attendance":
                    tot_c.value = r["worked_days"]
                    tot_c.alignment = align_c
                    tot_c.number_format = "#,##0.##"
                else:
                    tot_c.value = f"=SUM({first_day_let}{m_row}:{last_day_let}{m_row})"
                    tot_c.alignment = align_r
                    tot_c.number_format = "#,##0.00" if m_label == "Daily Wage (₹)" else "#,##0.##"

            ws_d.merge_cells(start_row=start_m_row, start_column=1, end_row=start_m_row + 3, end_column=1)
            ws_d.merge_cells(start_row=start_m_row, start_column=2, end_row=start_m_row + 3, end_column=2)
            reg_cur += 4

        for c_idx, width in ALL_COL_WIDTHS.items():
            ws_d.column_dimensions[get_column_letter(c_idx)].width = width
        for day_num in range(1, num_days + 1):
            col_idx = 3 + day_num
            if col_idx not in ALL_COL_WIDTHS or col_idx >= 4:
                ws_d.column_dimensions[get_column_letter(col_idx)].width = max(
                    ALL_COL_WIDTHS.get(col_idx, 9), 9
                )
        ws_d.column_dimensions[get_column_letter(tot_col_idx)].width = max(
            ALL_COL_WIDTHS.get(tot_col_idx, 12), 12
        )
        ws_d.freeze_panes = "D4"

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    filename = f"HRMS_Monthly_Data_{target_year}_{target_month:02d}.xlsx"
    response = HttpResponse(
        buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def bulk_update_salary_type(request):
    """Bulk update salary_type ('Monthly' or 'Dihari') by employee_ids or department_id."""
    salary_type = request.data.get("salary_type")
    if salary_type not in ("Monthly", "Dihari"):
        return Response({"error": "salary_type must be 'Monthly' or 'Dihari'."}, status=status.HTTP_400_BAD_REQUEST)

    emp_ids = request.data.get("employee_ids") or []
    dept_id = request.data.get("department_id")

    qs = Employee.objects.filter(status="Active")
    if emp_ids:
        qs = qs.filter(id__in=emp_ids)
    elif dept_id:
        qs = qs.filter(department_id=dept_id)
    else:
        return Response({"error": "Provide employee_ids or department_id."}, status=status.HTTP_400_BAD_REQUEST)

    updated = qs.update(salary_type=salary_type)
    return Response({"ok": True, "updated": updated, "salary_type": salary_type})

import datetime

from decimal import Decimal

from django.db.models import Sum

from django.http import HttpResponse

from rest_framework import status

from rest_framework.decorators import api_view, permission_classes

from rest_framework.permissions import AllowAny

from rest_framework.response import Response



from .models import MixingEntry





def serialize_entry(entry):

    date_val = entry.date

    if hasattr(date_val, "strftime"):

        date_str = date_val.strftime("%Y-%m-%d")

    else:

        date_str = str(date_val)



    return {

        "id": entry.id,

        "date": date_str,

        "compound": {

            "ct": float(entry.compound_ct),

            "cc": float(entry.compound_cc),

            "crt": float(entry.compound_crt),

            "ncc": float(entry.compound_ncc),

            "nct": float(entry.compound_nct),

            "nrt": float(entry.compound_nrt),

            "tar": float(entry.compound_tar),

            "cycle_tube": float(entry.compound_cycle_tube),

            "moulding_tube": float(entry.compound_moulding_tube),

            "auto_tyre": float(entry.compound_auto_tyre),

            "lcv_tyre": float(entry.compound_lcv_tyre),

            "auto_calender": float(entry.compound_auto_calender),

            "tractor": float(entry.compound_tractor),

            "total": float(entry.compound_total),

        },

        "rubber": {

            "ct": float(entry.rubber_ct),

            "cc": float(entry.rubber_cc),

            "crt": float(entry.rubber_crt),

            "ncc": float(entry.rubber_ncc),

            "nct": float(entry.rubber_nct),

            "nrt": float(entry.rubber_nrt),

            "tar": float(entry.rubber_tar),

            "cycle_tube": float(entry.rubber_cycle_tube),

            "moulding_tube": float(entry.rubber_moulding_tube),

            "auto_tyre": float(entry.rubber_auto_tyre),

            "lcv_tyre": float(entry.rubber_lcv_tyre),

            "auto_calender": float(entry.rubber_auto_calender),

            "tractor": float(entry.rubber_tractor),

            "total": float(entry.rubber_total),

        },

        "reconciliation": {

            "rubber_bdls": float(entry.rubber_bdls),

            "rubber_kgs": float(entry.rubber_kgs),

            "diff": float(entry.diff),

        },

        "notes": entry.notes or "",

    }





@api_view(["GET", "POST"])

@permission_classes([AllowAny])

def mixing_sheet_view(request):

    """

    GET: Returns mixing entries for month/year or date range with totals.

    POST: Creates or updates an entry for a specific date.

    """

    if request.method == "GET":

        month = request.GET.get("month")

        year = request.GET.get("year")

        start_date = request.GET.get("start_date")

        end_date = request.GET.get("end_date")



        queryset = MixingEntry.objects.all()



        if start_date and end_date:

            queryset = queryset.filter(date__range=[start_date, end_date])

        elif month and year:

            queryset = queryset.filter(date__year=int(year), date__month=int(month))

        else:

            # Default to the latest available entry's month and year

            latest_entry = MixingEntry.objects.order_by("-date").first()

            if latest_entry:

                active_year = latest_entry.date.year

                active_month = latest_entry.date.month

            else:

                today = datetime.date.today()

                active_year = today.year

                active_month = today.month

            queryset = queryset.filter(date__year=active_year, date__month=active_month)



        entries = list(queryset.order_by("date"))

        data = [serialize_entry(e) for e in entries]



        # Calculate monthly totals

        monthly_totals = {

            "compound_total": sum(float(e.compound_total) for e in entries),

            "rubber_total": sum(float(e.rubber_total) for e in entries),

            "rubber_bdls": sum(float(e.rubber_bdls) for e in entries),

            "rubber_kgs": sum(float(e.rubber_kgs) for e in entries),

            "diff": sum(float(e.diff) for e in entries),

            "compound_breakdown": {

                "ct": sum(float(e.compound_ct) for e in entries),

                "cc": sum(float(e.compound_cc) for e in entries),

                "crt": sum(float(e.compound_crt) for e in entries),

                "ncc": sum(float(e.compound_ncc) for e in entries),

                "nct": sum(float(e.compound_nct) for e in entries),

                "nrt": sum(float(e.compound_nrt) for e in entries),

                "tar": sum(float(e.compound_tar) for e in entries),

                "cycle_tube": sum(float(e.compound_cycle_tube) for e in entries),

                "moulding_tube": sum(float(e.compound_moulding_tube) for e in entries),

                "auto_tyre": sum(float(e.compound_auto_tyre) for e in entries),

                "lcv_tyre": sum(float(e.compound_lcv_tyre) for e in entries),

                "auto_calender": sum(float(e.compound_auto_calender) for e in entries),

                "tractor": sum(float(e.compound_tractor) for e in entries),

            },

            "rubber_breakdown": {

                "ct": sum(float(e.rubber_ct) for e in entries),

                "cc": sum(float(e.rubber_cc) for e in entries),

                "crt": sum(float(e.rubber_crt) for e in entries),

                "ncc": sum(float(e.rubber_ncc) for e in entries),

                "nct": sum(float(e.rubber_nct) for e in entries),

                "nrt": sum(float(e.rubber_nrt) for e in entries),

                "tar": sum(float(e.rubber_tar) for e in entries),

                "cycle_tube": sum(float(e.rubber_cycle_tube) for e in entries),

                "moulding_tube": sum(float(e.rubber_moulding_tube) for e in entries),

                "auto_tyre": sum(float(e.rubber_auto_tyre) for e in entries),

                "lcv_tyre": sum(float(e.rubber_lcv_tyre) for e in entries),

                "auto_calender": sum(float(e.rubber_auto_calender) for e in entries),

                "tractor": sum(float(e.rubber_tractor) for e in entries),

            },

        }



        return Response({

            "status": "success",

            "active_month": str(active_month if not (month and year) else month),

            "active_year": str(active_year if not (month and year) else year),

            "count": len(data),

            "entries": data,

            "totals": monthly_totals,

        })



    elif request.method == "POST":

        payload = request.data

        date_str = payload.get("date")

        if not date_str:

            return Response({"error": "Date is required"}, status=status.HTTP_400_BAD_REQUEST)



        # Ensure parsed date object

        if isinstance(date_str, str):

            try:

                parsed_date = datetime.datetime.strptime(date_str[:10], "%Y-%m-%d").date()

            except ValueError:

                return Response({"error": "Invalid date format, expected YYYY-MM-DD"}, status=status.HTTP_400_BAD_REQUEST)

        else:

            parsed_date = date_str



        compound = payload.get("compound", {})

        rubber = payload.get("rubber", {})

        reconciliation = payload.get("reconciliation", {})



        entry, created = MixingEntry.objects.get_or_create(date=parsed_date)



        # Compound fields

        entry.compound_ct = Decimal(str(compound.get("ct", 0) or 0))

        entry.compound_cc = Decimal(str(compound.get("cc", 0) or 0))

        entry.compound_crt = Decimal(str(compound.get("crt", 0) or 0))

        entry.compound_ncc = Decimal(str(compound.get("ncc", 0) or 0))

        entry.compound_nct = Decimal(str(compound.get("nct", 0) or 0))

        entry.compound_nrt = Decimal(str(compound.get("nrt", 0) or 0))

        entry.compound_tar = Decimal(str(compound.get("tar", 0) or 0))

        entry.compound_cycle_tube = Decimal(str(compound.get("cycle_tube", 0) or 0))

        entry.compound_moulding_tube = Decimal(str(compound.get("moulding_tube", 0) or 0))

        entry.compound_auto_tyre = Decimal(str(compound.get("auto_tyre", 0) or 0))

        entry.compound_lcv_tyre = Decimal(str(compound.get("lcv_tyre", 0) or 0))

        entry.compound_auto_calender = Decimal(str(compound.get("auto_calender", 0) or 0))

        entry.compound_tractor = Decimal(str(compound.get("tractor", 0) or 0))



        # Rubber fields

        entry.rubber_ct = Decimal(str(rubber.get("ct", 0) or 0))

        entry.rubber_cc = Decimal(str(rubber.get("cc", 0) or 0))

        entry.rubber_crt = Decimal(str(rubber.get("crt", 0) or 0))

        entry.rubber_ncc = Decimal(str(rubber.get("ncc", 0) or 0))

        entry.rubber_nct = Decimal(str(rubber.get("nct", 0) or 0))

        entry.rubber_nrt = Decimal(str(rubber.get("nrt", 0) or 0))

        entry.rubber_tar = Decimal(str(rubber.get("tar", 0) or 0))

        entry.rubber_cycle_tube = Decimal(str(rubber.get("cycle_tube", 0) or 0))

        entry.rubber_moulding_tube = Decimal(str(rubber.get("moulding_tube", 0) or 0))

        entry.rubber_auto_tyre = Decimal(str(rubber.get("auto_tyre", 0) or 0))

        entry.rubber_lcv_tyre = Decimal(str(rubber.get("lcv_tyre", 0) or 0))

        entry.rubber_auto_calender = Decimal(str(rubber.get("auto_calender", 0) or 0))

        entry.rubber_tractor = Decimal(str(rubber.get("tractor", 0) or 0))



        # Reconciliation

        entry.rubber_bdls = Decimal(str(reconciliation.get("rubber_bdls", 0) or 0))

        entry.notes = payload.get("notes", "")



        entry.save()



        # Automatically sync to Cycle Tyre, Cycle Tube, and Auto Tyre Daily Summary sheets

        sync_mixing_to_summaries(entry)



        return Response({

            "status": "success",

            "message": "Entry created successfully" if created else "Entry updated successfully",

            "entry": serialize_entry(entry),

        })





def sync_mixing_to_summaries(entry):

    """

    Syncs the mixing sheet compound values to the 3 daily summary sheets:

    1. Cycle Tyre Summary -> mixing_actual_compound = CT + CC + CRT + NCC + NCT + NRT (Compound side)

    2. Cycle Tube Summary -> actual_mixing_compound = Air Bag & Tar + Cycle Tube (Compound side)

    3. Auto Tyre Summary  -> mixing_actual_compound = Moulding Tube + Auto Tyre + LCV Tyre + Auto Calender + Tractor (Rubber side)

    """

    try:

        from cycletyres.models import CycleTyreDailyManualEntry

        from cycletube.models import CycleTubeDailyManualEntry

        from stock.models import DailyProductionManualEntry



        entry_date = entry.date



        # 1. Cycle Tyre: CT + CC + CRT + NCC + NCT + NRT (Compound Side)

        cycle_tyre_mix = (

            (entry.compound_ct or Decimal("0.00"))

            + (entry.compound_cc or Decimal("0.00"))

            + (entry.compound_crt or Decimal("0.00"))

            + (entry.compound_ncc or Decimal("0.00"))

            + (entry.compound_nct or Decimal("0.00"))

            + (entry.compound_nrt or Decimal("0.00"))
            
            + (entry.compound_tar or Decimal("0.00"))

        )

        ct_entry, _ = CycleTyreDailyManualEntry.objects.get_or_create(date=entry_date)

        ct_entry.mixing_actual_compound = cycle_tyre_mix

        ct_entry.save()



        # 2. Cycle Tube: Air Bag & Tar + Cycle Tube + Moulding Tube (Compound Side)

        cycle_tube_mix = (

            (entry.compound_cycle_tube or Decimal("0.00"))

            + (entry.compound_moulding_tube or Decimal("0.00"))

        )

        tube_entry, _ = CycleTubeDailyManualEntry.objects.get_or_create(date=entry_date)

        tube_entry.actual_mixing_compound = cycle_tube_mix

        tube_entry.save()



        # 3. Auto Tyre: Auto Tyre + LCV Tyre + Auto Calender + Tractor (COMPOUND SIDE)

        auto_tyre_mix = (

            (entry.compound_auto_tyre or Decimal("0.00"))

            + (entry.compound_lcv_tyre or Decimal("0.00"))

            + (entry.compound_auto_calender or Decimal("0.00"))

            + (entry.compound_tractor or Decimal("0.00"))

        )

        auto_entry, _ = DailyProductionManualEntry.objects.get_or_create(date=entry_date)

        auto_entry.mixing_actual_compound = auto_tyre_mix

        auto_entry.save()



    except Exception as e:

        print(f"Error syncing mixing to summaries for {entry.date}: {e}")





@api_view(["DELETE"])

@permission_classes([AllowAny])

def delete_mixing_entry(request, entry_id):

    try:

        from decimal import Decimal

        entry = MixingEntry.objects.get(id=entry_id)

        entry_date = entry.date

        entry.delete()



        # Reset daily summary actual mixing compound for this date

        try:

            from cycletyres.models import CycleTyreDailyManualEntry

            from cycletube.models import CycleTubeDailyManualEntry

            from stock.models import DailyProductionManualEntry



            ct = CycleTyreDailyManualEntry.objects.filter(date=entry_date).first()

            if ct:

                ct.mixing_actual_compound = Decimal("0.00")

                ct.save()

            tube = CycleTubeDailyManualEntry.objects.filter(date=entry_date).first()

            if tube:

                tube.actual_mixing_compound = Decimal("0.00")

                tube.save()

            auto = DailyProductionManualEntry.objects.filter(date=entry_date).first()

            if auto:

                auto.mixing_actual_compound = Decimal("0.00")

                auto.save()

        except Exception as sync_err:

            print(f"Error resetting summaries after deleting mixing entry: {sync_err}")



        return Response({"status": "success", "message": "Entry deleted"})

    except MixingEntry.DoesNotExist:

        return Response({"error": "Entry not found"}, status=status.HTTP_404_NOT_FOUND)





@api_view(["GET"])

@permission_classes([AllowAny])

def export_excel_view(request):

    """

    Exports the exact Excel format as Compound All sheet.

    """

    import openpyxl

    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side



    month = request.GET.get("month")

    year = request.GET.get("year")

    queryset = MixingEntry.objects.all()

    if month and year:

        queryset = queryset.filter(date__year=int(year), date__month=int(month))

    entries = list(queryset.order_by("date"))



    wb = openpyxl.Workbook()

    ws = wb.active

    ws.title = "Compound & Rubber"



    # Header styling

    thin_border = Border(

        left=Side(style='thin', color='D0D5DD'),

        right=Side(style='thin', color='D0D5DD'),

        top=Side(style='thin', color='D0D5DD'),

        bottom=Side(style='thin', color='D0D5DD')

    )

    header_fill_compound = PatternFill(start_color="E0F2FE", end_color="E0F2FE", fill_type="solid")

    header_fill_rubber = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")

    header_fill_totals = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")



    # Titles

    ws.merge_cells("A1:N1")

    ws["A1"] = f"COMPOUND MIXING SHEET - {month}/{year}" if month else "COMPOUND MIXING SHEET"

    ws["A1"].font = Font(name="Calibri", size=13, bold=True, color="0369A1")

    ws["A1"].alignment = Alignment(horizontal="center")



    ws.merge_cells("O1:AE1")

    ws["O1"] = f"RUBBER CONSUMPTION & RECONCILIATION - {month}/{year}" if month else "RUBBER RECONCILIATION"

    ws["O1"].font = Font(name="Calibri", size=13, bold=True, color="92400E")

    ws["O1"].alignment = Alignment(horizontal="center")



    # Headers

    headers = [

        # Compound

        "Date", "CT", "CC", "CRT", "NCC", "NCT", "NRT", "Tar/AirBag", "Cycle Tube", "Moulding Tube", "Auto Tyre", "LCV Tyre", "Auto Calender", "Tractor", "Total Compound",

        # Rubber

        "Date", "CT", "CC", "CRT", "NCC", "NCT", "NRT", "Tar/AirBag", "Cycle Tube", "Moulding Tube", "Auto Tyre", "LCV Tyre", "Auto Calender", "Tractor", "Total Rubber",

        # Reconciliation

        "Rubber Bdls", "Rubber Kgs", "Diff"

    ]



    for col_num, header in enumerate(headers, 1):

        cell = ws.cell(row=2, column=col_num, value=header)

        cell.font = Font(name="Calibri", size=10, bold=True)

        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

        cell.border = thin_border

        if col_num <= 15:

            cell.fill = header_fill_compound

        elif col_num <= 29:

            cell.fill = header_fill_rubber

        else:

            cell.fill = header_fill_totals



    row_num = 3

    for e in entries:

        row_vals = [

            e.date.strftime("%d-%m-%Y"),

            float(e.compound_ct), float(e.compound_cc), float(e.compound_crt), float(e.compound_ncc),

            float(e.compound_nct), float(e.compound_nrt), float(e.compound_tar), float(e.compound_cycle_tube),

            float(e.compound_moulding_tube), float(e.compound_auto_tyre), float(e.compound_lcv_tyre),

            float(e.compound_auto_calender), float(e.compound_tractor), float(e.compound_total),



            e.date.strftime("%d-%m-%Y"),

            float(e.rubber_ct), float(e.rubber_cc), float(e.rubber_crt), float(e.rubber_ncc),

            float(e.rubber_nct), float(e.rubber_nrt), float(e.rubber_tar), float(e.rubber_cycle_tube),

            float(e.rubber_moulding_tube), float(e.rubber_auto_tyre), float(e.rubber_lcv_tyre),

            float(e.rubber_auto_calender), float(e.rubber_tractor), float(e.rubber_total),



            float(e.rubber_bdls), float(e.rubber_kgs), float(e.diff)

        ]

        for col_num, val in enumerate(row_vals, 1):

            c = ws.cell(row=row_num, column=col_num, value=val if val != 0 else "")

            c.border = thin_border

            c.alignment = Alignment(horizontal="center" if col_num in (1, 16) else "right")

        row_num += 1



    response = HttpResponse(

        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",

    )

    response["Content-Disposition"] = f'attachment; filename="Compound_Mixing_{month or "all"}_{year or ""}.xlsx"'

    wb.save(response)

    return response





# ─── Tally Card / Stock Ledger APIs ───────────────────────────────────────────



from .models import MaterialGroup, Material, StockEntry





@api_view(["GET", "POST"])

@permission_classes([AllowAny])

def material_group_list(request):

    """GET: list all groups. POST: create group."""

    if request.method == "GET":

        groups = MaterialGroup.objects.all()

        data = [{"id": g.id, "name": g.name} for g in groups]

        return Response(data)

    name = request.data.get("name", "").strip()

    if not name:

        return Response({"error": "name required"}, status=status.HTTP_400_BAD_REQUEST)

    if MaterialGroup.objects.filter(name=name).exists():

        return Response({"error": "Group already exists"}, status=status.HTTP_400_BAD_REQUEST)

    g = MaterialGroup.objects.create(name=name)

    return Response({"id": g.id, "name": g.name}, status=status.HTTP_201_CREATED)





@api_view(["DELETE"])

@permission_classes([AllowAny])

def material_group_detail(request, pk):

    """DELETE a group."""

    try:

        g = MaterialGroup.objects.get(pk=pk)

    except MaterialGroup.DoesNotExist:

        return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

    g.delete()

    return Response({"ok": True})









@api_view(["GET", "POST"])

@permission_classes([AllowAny])

def material_list(request):

    """GET: list all materials (optionally filter by group_id). POST: create material."""

    if request.method == "GET":

        group_id = request.GET.get("group_id")

        qs = Material.objects.select_related("group").all()

        if group_id:

            qs = qs.filter(group_id=group_id)

        data = [

            {

                "id": m.id,

                "name": m.name,

                "group_id": m.group_id,

                "group_name": m.group.name,

                "unit": m.unit,

                "minimum_stock": float(m.minimum_stock),

                "standard_rate": float(m.standard_rate or 0),

                "hsn_code": m.hsn_code or "",

            }

            for m in qs

        ]

        return Response(data)

    # POST

    group_id = request.data.get("group_id")

    name = request.data.get("name", "").strip()

    unit = request.data.get("unit", "Kg")

    minimum_stock = request.data.get("minimum_stock", 0)

    standard_rate = request.data.get("standard_rate", 0)

    hsn_code = request.data.get("hsn_code", "").strip()

    if not group_id or not name:

        return Response({"error": "group_id and name required"}, status=status.HTTP_400_BAD_REQUEST)

    try:

        group = MaterialGroup.objects.get(pk=group_id)

    except MaterialGroup.DoesNotExist:

        return Response({"error": "Group not found"}, status=status.HTTP_404_NOT_FOUND)

    m = Material.objects.create(

        group=group,

        name=name,

        unit=unit,

        minimum_stock=minimum_stock or 0,

        standard_rate=standard_rate or 0,

        hsn_code=hsn_code

    )

    return Response({

        "id": m.id,

        "name": m.name,

        "group_id": m.group_id,

        "group_name": group.name,

        "unit": m.unit,

        "minimum_stock": float(m.minimum_stock),

        "standard_rate": float(m.standard_rate),

        "hsn_code": m.hsn_code,

    }, status=status.HTTP_201_CREATED)





@api_view(["DELETE"])

@permission_classes([AllowAny])

def material_detail(request, pk):

    """DELETE a material."""

    try:

        m = Material.objects.get(pk=pk)

    except Material.DoesNotExist:

        return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

    m.delete()

    return Response({"ok": True})





@api_view(["GET", "POST"])

@permission_classes([AllowAny])

def stock_entry_list(request):

    """

    GET: tally ledger — filterable by material_id, from_date, to_date.

    POST: create/update today's stock entry for a material with purchase costing.

    """

    if request.method == "GET":

        qs = StockEntry.objects.select_related("material", "material__group", "created_by").order_by("-date", "-id")

        material_id = request.GET.get("material_id")

        from_date = request.GET.get("from_date")

        to_date = request.GET.get("to_date")

        if material_id:

            qs = qs.filter(material_id=material_id)

        if from_date:

            qs = qs.filter(date__gte=from_date)

        if to_date:

            qs = qs.filter(date__lte=to_date)



        today_str = str(datetime.date.today())

        data = []

        for e in qs:

            data.append({

                "id": e.id,

                "date": str(e.date),

                "is_today": str(e.date) == today_str,

                "material_id": e.material_id,

                "material_name": e.material.name,

                "group_name": e.material.group.name,

                "unit": e.material.unit,

                "opening": float(e.opening),

                "received_quantity": float(e.received_quantity),

                "received_by": e.received_by or "",

                "supplier_name": e.supplier_name or "",

                "bill_challan_no": e.bill_challan_no or "",

                "vehicle_no": e.vehicle_no or "",

                "rate_per_unit": float(e.rate_per_unit or 0),

                "total_cost": float(e.total_cost or 0),

                "used_quantity": float(e.used_quantity),

                "closing": float(e.closing),

                "notes": e.notes or "",

                "created_by": e.created_by.get_full_name() or e.created_by.username if e.created_by else "",

            })

        return Response(data)



    # POST - create or update entry

    material_id = request.data.get("material_id")

    date_str = request.data.get("date")

    received_quantity = request.data.get("received_quantity", 0)

    used_quantity = request.data.get("used_quantity", 0)

    received_by = request.data.get("received_by", "")

    supplier_name = request.data.get("supplier_name", "")

    bill_challan_no = request.data.get("bill_challan_no", "")

    vehicle_no = request.data.get("vehicle_no", "")

    rate_per_unit = request.data.get("rate_per_unit", 0)

    notes = request.data.get("notes", "")



    if not material_id or not date_str:

        return Response({"error": "material_id and date required"}, status=status.HTTP_400_BAD_REQUEST)



    try:

        material = Material.objects.get(pk=material_id)

    except Material.DoesNotExist:

        return Response({"error": "Material not found"}, status=status.HTTP_404_NOT_FOUND)



    import datetime as dt

    try:

        entry_date = dt.date.fromisoformat(date_str)

    except ValueError:

        return Response({"error": "Invalid date format"}, status=status.HTTP_400_BAD_REQUEST)



    # Get opening = previous entry's closing

    previous = StockEntry.objects.filter(material=material, date__lt=entry_date).order_by("-date", "-id").first()

    opening = previous.closing if previous else Decimal("0")

    recv = Decimal(str(received_quantity or 0))

    used = Decimal(str(used_quantity or 0))

    rate = Decimal(str(rate_per_unit or 0))

    closing = opening + recv - used

    cost = rate * recv if rate and recv else Decimal("0")



    entry, created = StockEntry.objects.update_or_create(

        material=material,

        date=entry_date,

        defaults={

            "opening": opening,

            "received_quantity": recv,

            "received_by": received_by or "",

            "supplier_name": supplier_name or "",

            "bill_challan_no": bill_challan_no or "",

            "vehicle_no": vehicle_no or "",

            "rate_per_unit": rate,

            "total_cost": cost,

            "used_quantity": used,

            "closing": closing,

            "notes": notes or "",

        }

    )

    StockEntry.recalculate_ledger(material.id, from_date=entry_date)

    entry.refresh_from_db()



    return Response({

        "id": entry.id,

        "date": str(entry.date),

        "material_id": entry.material_id,

        "material_name": material.name,

        "group_name": material.group.name,

        "unit": material.unit,

        "opening": float(entry.opening),

        "received_quantity": float(entry.received_quantity),

        "received_by": entry.received_by,

        "supplier_name": entry.supplier_name,

        "bill_challan_no": entry.bill_challan_no,

        "vehicle_no": entry.vehicle_no,

        "rate_per_unit": float(entry.rate_per_unit),

        "total_cost": float(entry.total_cost),

        "used_quantity": float(entry.used_quantity),

        "closing": float(entry.closing),

        "notes": entry.notes,

    }, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)





@api_view(["DELETE"])

@permission_classes([AllowAny])

def stock_entry_detail(request, pk):

    """DELETE a stock entry."""

    try:

        e = StockEntry.objects.get(pk=pk)

    except StockEntry.DoesNotExist:

        return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)

    mat_id = e.material_id

    entry_date = e.date

    e.delete()

    StockEntry.recalculate_ledger(mat_id, from_date=entry_date)

    return Response({"ok": True})





@api_view(["POST"])

@permission_classes([AllowAny])

def bulk_shift_entry(request):

    """

    Bulk save/update an entire day's shift transactions for multiple materials.

    Payload: { "date": "YYYY-MM-DD", "entries": [ { "material_id": 1, "received_quantity": 0, "used_quantity": 50, ... } ] }

    """

    date_str = request.data.get("date")

    entries_data = request.data.get("entries", [])

    if not date_str or not isinstance(entries_data, list):

        return Response({"error": "date and entries array required"}, status=status.HTTP_400_BAD_REQUEST)



    import datetime as dt

    try:

        entry_date = dt.date.fromisoformat(date_str)

    except ValueError:

        return Response({"error": "Invalid date format"}, status=status.HTTP_400_BAD_REQUEST)



    saved_count = 0

    errors = []

    affected_materials = set()



    for item in entries_data:

        mat_id = item.get("material_id")

        if not mat_id:

            continue

        try:

            material = Material.objects.get(pk=mat_id)

        except Material.DoesNotExist:

            errors.append(f"Material {mat_id} not found")

            continue



        recv = Decimal(str(item.get("received_quantity") or 0))

        used = Decimal(str(item.get("used_quantity") or 0))

        rate = Decimal(str(item.get("rate_per_unit") or 0))

        

        # Skip if both are zero and no existing entry

        existing = StockEntry.objects.filter(material=material, date=entry_date).first()

        if recv == 0 and used == 0 and not existing:

            continue



        prev = StockEntry.objects.filter(material=material, date__lt=entry_date).order_by("-date", "-id").first()

        opening = prev.closing if prev else Decimal("0")

        closing = opening + recv - used

        cost = rate * recv if rate and recv else Decimal("0")



        StockEntry.objects.update_or_create(

            material=material,

            date=entry_date,

            defaults={

                "opening": opening,

                "received_quantity": recv,

                "used_quantity": used,

                "rate_per_unit": rate,

                "total_cost": cost,

                "closing": closing,

                "received_by": item.get("received_by", ""),

                "supplier_name": item.get("supplier_name", ""),

                "bill_challan_no": item.get("bill_challan_no", ""),

                "vehicle_no": item.get("vehicle_no", ""),

                "notes": item.get("notes", ""),

            }

        )

        saved_count += 1

        affected_materials.add(material.id)



    for m_id in affected_materials:

        StockEntry.recalculate_ledger(m_id, from_date=entry_date)



    return Response({

        "ok": True,

        "saved_count": saved_count,

        "errors": errors,

        "date": date_str,

    }, status=status.HTTP_200_OK)





def _build_latest_entry_maps():
    """Single-pass fetch of latest StockEntry and latest costed StockEntry per material."""
    from .models import StockEntry
    latest_by_mat = {}
    latest_cost_by_mat = {}
    for row in (
        StockEntry.objects.values(
            "material_id", "date", "closing", "rate_per_unit", "id"
        ).order_by("material_id", "-date", "-id")
    ):
        mid = row["material_id"]
        if mid not in latest_by_mat:
            latest_by_mat[mid] = row
        if mid not in latest_cost_by_mat and float(row["rate_per_unit"] or 0) > 0:
            latest_cost_by_mat[mid] = float(row["rate_per_unit"])
    return latest_by_mat, latest_cost_by_mat


@api_view(["GET"])
@permission_classes([AllowAny])
def current_stock_view(request):
    """GET: current stock (latest closing) for all materials, grouped with latest costed valuation."""
    from .models import MaterialGroup

    groups = MaterialGroup.objects.prefetch_related("materials").all()
    latest_by_mat, latest_cost_by_mat = _build_latest_entry_maps()

    result = []
    total_val = 0.0

    for group in groups:
        items = []
        group_val = 0.0
        for material in group.materials.all():
            last = latest_by_mat.get(material.id)
            closing = float(last["closing"]) if last else 0.0
            last_date = str(last["date"]) if last else None
            is_low = closing <= float(material.minimum_stock) and float(material.minimum_stock) > 0

            last_rate = float(last["rate_per_unit"] or 0) if last else 0.0
            rate = (
                last_rate
                if last_rate > 0
                else latest_cost_by_mat.get(material.id, float(material.standard_rate or 0))
            )
            item_val = max(0.0, closing * rate)
            group_val += item_val

            items.append({
                "material_id": material.id,
                "material_name": material.name,
                "unit": material.unit,
                "minimum_stock": float(material.minimum_stock),
                "standard_rate": float(material.standard_rate or 0),
                "effective_rate": round(rate, 2),
                "valuation": round(item_val, 2),
                "closing_stock": closing,
                "last_entry_date": last_date,
                "is_low": is_low,
            })

        total_val += group_val
        result.append({
            "group_id": group.id,
            "group_name": group.name,
            "group_valuation": round(group_val, 2),
            "materials": items,
        })

    return Response({
        "groups": result,
        "total_valuation": round(total_val, 2),
    })


_GROUP_LEAD_TIMES = {
    "Rubbers": 7,
    "Chemical & Carbon": 7,
    "Processing Oils": 6,
    "Fillers": 5,
    "Other Main": 10,
    "Tube Valve": 10,
    "Boiler": 7,
    "Engineering": 7,
    "Miscellaneous": 7,
}
_COMPOUNDING_MASS_GROUPS = {"Rubbers", "Chemical & Carbon", "Fillers", "Processing Oils"}


def _round_reorder_qty(qty, unit):
    import math
    if qty <= 0:
        return 0
    u = (unit or "").strip().lower()
    if u in ("kg", "kgs", "ltr", "ltrs", "liter", "liters"):
        if qty >= 100:
            return int(math.ceil(qty / 10.0) * 10)
        return int(math.ceil(qty / 5.0) * 5)
    return max(1, int(math.ceil(qty)))


def _compute_intelligent_forecast():
    """
    Adaptive multi-horizon raw-material forecasting & risk intelligence engine:
    - Anchors burn windows to the latest full factory daily-sheet date (avoids partial-day zero bias).
    - Blends 7d / 14d / 30d / 60d / 90d consumption with surge/EWMA weighting.
    - Detects episodic batch-draw items (low active days, large batch draws) vs continuous lines.
    - Distinguishes true active shortages from Negative Ledger anomalies (unentered GRNs) and
      Dormant/Zero-Demand items (0 usage in 90 days) so dead spares never trigger stoppage alarms.
    - Computes statistical 95% service-level Dynamic Safety Stock (Z * sigma * sqrt(LT) + mu * LT)
      and true compounding Kg/day + Ltr/day factory burn rates.
    """
    import datetime as dt
    import math
    from collections import defaultdict
    from django.db.models import Count, Max, Sum
    from .models import Material, StockEntry

    today = dt.date.today()
    date_stats = list(
        StockEntry.objects.filter(date__lte=today)
        .values("date")
        .annotate(c=Count("id"), total_used=Sum("used_quantity"))
        .order_by("-date")[:120]
    )

    full_sheet_row = next((r for r in date_stats if r["c"] >= 20), None)
    latest_overall_row = date_stats[0] if date_stats else None
    anchor_date = (
        full_sheet_row["date"]
        if full_sheet_row
        else (latest_overall_row["date"] if latest_overall_row else today)
    )
    latest_entry_date = latest_overall_row["date"] if latest_overall_row else anchor_date
    data_lag_days = max(0, (today - anchor_date).days)

    w7_start = anchor_date - dt.timedelta(days=6)
    w14_start = anchor_date - dt.timedelta(days=13)
    w30_start = anchor_date - dt.timedelta(days=29)
    w60_start = anchor_date - dt.timedelta(days=59)
    w90_start = anchor_date - dt.timedelta(days=89)

    factory_op_dates_30d = sorted({
        r["date"]
        for r in date_stats
        if w30_start <= r["date"] <= anchor_date and float(r["total_used"] or 0) > 0
    })
    n_factory_op_30d = max(1, len(factory_op_dates_30d))

    # Bulk fetch metadata & 90-day ledger in 4 constant-count queries
    materials = list(Material.objects.select_related("group").order_by("group__name", "name"))
    latest_by_mat, latest_cost_by_mat = _build_latest_entry_maps()

    last_used_map = dict(
        StockEntry.objects.filter(used_quantity__gt=0)
        .values("material_id")
        .annotate(d=Max("date"))
        .values_list("material_id", "d")
    )
    last_inward_map = dict(
        StockEntry.objects.filter(received_quantity__gt=0)
        .values("material_id")
        .annotate(d=Max("date"))
        .values_list("material_id", "d")
    )

    daily_used_by_mat = defaultdict(lambda: defaultdict(float))
    daily_recv_by_mat = defaultdict(lambda: defaultdict(float))
    for row in StockEntry.objects.filter(date__gte=w90_start, date__lte=today).values(
        "material_id", "date", "used_quantity", "received_quantity"
    ):
        mid = row["material_id"]
        d = row["date"]
        u = float(row["used_quantity"] or 0)
        r = float(row["received_quantity"] or 0)
        if u > 0:
            daily_used_by_mat[mid][d] += u
        if r > 0:
            daily_recv_by_mat[mid][d] += r

    forecast_list = []
    total_inventory_val = 0.0
    total_daily_burn_kg = 0.0
    total_daily_burn_ltr = 0.0
    estimated_urgent_po_cost = 0.0

    critical_count = 0
    low_count = 0
    healthy_count = 0
    overstocked_count = 0
    dormant_count = 0
    anomaly_count = 0

    for mat in materials:
        mid = mat.id
        group_name = mat.group.name
        unit = mat.unit or "Kg"
        per_bag = float(mat.per_bag or 0)
        min_stock = float(mat.minimum_stock or 0)

        last = latest_by_mat.get(mid)
        closing = float(last["closing"]) if last else 0.0
        last_entry_d = last["date"] if last else None
        last_rate = float(last["rate_per_unit"] or 0) if last else 0.0
        rate = (
            last_rate
            if last_rate > 0
            else latest_cost_by_mat.get(mid, float(mat.standard_rate or 0))
        )
        item_val = max(0.0, closing * rate)
        total_inventory_val += item_val

        used_days = daily_used_by_mat[mid]
        recv_days = daily_recv_by_mat[mid]

        # Post-anchor usage is added ONLY if logged so unentered post-anchor days never dilute velocity
        post_used = sum(v for d, v in used_days.items() if anchor_date < d <= today)
        u7 = sum(v for d, v in used_days.items() if w7_start <= d <= anchor_date) + post_used
        u14 = sum(v for d, v in used_days.items() if w14_start <= d <= anchor_date) + post_used
        u30 = sum(v for d, v in used_days.items() if w30_start <= d <= anchor_date) + post_used
        u60 = sum(v for d, v in used_days.items() if w60_start <= d <= anchor_date) + post_used
        u90 = sum(v for d, v in used_days.items() if w90_start <= d <= anchor_date) + post_used
        r30 = sum(v for d, v in recv_days.items() if w30_start <= d <= today)

        active_dates_30 = [d for d, v in used_days.items() if w30_start <= d <= anchor_date and v > 0]
        active_dates_60 = [d for d, v in used_days.items() if w60_start <= d <= anchor_date and v > 0]
        active_days_30d = len(active_dates_30)
        active_days_60d = len(active_dates_60)
        max_single_day_30d = max((used_days[d] for d in active_dates_30), default=0.0)

        last_used_date = last_used_map.get(mid)
        last_inward_date = last_inward_map.get(mid)
        days_since_last_used = (anchor_date - last_used_date).days if last_used_date else None

        # Multi-horizon calendar velocities
        post_span = max(0, (today - anchor_date).days) if post_used > 0 else 0
        vel_7d = u7 / (7.0 + post_span)
        vel_14d = u14 / (14.0 + post_span)
        vel_30d = u30 / (30.0 + post_span)
        vel_60d = u60 / (60.0 + post_span)
        vel_90d = u90 / (90.0 + post_span)

        # Daily volatility over trailing 30 calendar days anchored at anchor_date
        cal_series_30 = [used_days.get(w30_start + dt.timedelta(days=i), 0.0) for i in range(30)]
        mean_30 = sum(cal_series_30) / 30.0
        var_30 = sum((x - mean_30) ** 2 for x in cal_series_30) / 29.0
        sigma_daily = math.sqrt(var_30)
        cv = (sigma_daily / mean_30) if mean_30 > 0 else 0.0

        active_day_burn = (
            (u30 / active_days_30d)
            if active_days_30d > 0
            else ((u60 / active_days_60d) if active_days_60d > 0 else 0.0)
        )
        avg_batch_size = (
            (u60 / active_days_60d)
            if active_days_60d > 0
            else ((u90 / max(1, len([d for d in used_days if used_days[d] > 0]))) if u90 > 0 else 0.0)
        )

        # Demand pattern classification
        if u90 <= 0 and r30 <= 0 and min_stock <= 0:
            demand_pattern = "DORMANT"
        elif active_days_30d >= 12:
            demand_pattern = "CONTINUOUS"
        elif active_days_30d >= 4:
            demand_pattern = "INTERMITTENT"
        elif u30 > 0:
            demand_pattern = "BATCH"
        else:
            demand_pattern = "OCCASIONAL"

        # Adaptive EWMA velocity
        trend_pct = 0.0
        if vel_30d > 0:
            trend_pct = round(((vel_7d - vel_30d) / vel_30d) * 100.0, 1)

        if demand_pattern == "DORMANT":
            forecast_vel = 0.0
            trend = "DORMANT"
        elif u30 <= 0:
            # Used in 31-90d window only
            forecast_vel = max(vel_60d, vel_90d)
            trend = "OCCASIONAL"
        elif demand_pattern == "BATCH":
            # Batch-drawn items should never drop to zero velocity in quiet weeks,
            # nor underestimate sudden 7d draws
            ewma = 0.45 * vel_7d + 0.30 * vel_14d + 0.25 * vel_30d
            baseline = 0.55 * vel_30d + 0.45 * max(vel_60d, vel_30d)
            forecast_vel = max(ewma, baseline)
            trend = "ACCELERATING" if (vel_7d > vel_30d * 1.25 and u7 > 0) else "BATCH"
        else:
            if vel_7d > vel_30d * 1.30 and u7 > 0:
                forecast_vel = 0.58 * vel_7d + 0.27 * vel_14d + 0.15 * vel_30d
                trend = "ACCELERATING"
            elif vel_7d < vel_30d * 0.65 and active_days_30d >= 8:
                forecast_vel = 0.40 * vel_7d + 0.35 * vel_14d + 0.25 * vel_30d
                trend = "DECELERATING"
            else:
                forecast_vel = 0.45 * vel_7d + 0.30 * vel_14d + 0.25 * vel_30d
                trend = "STEADY"

        forecast_vel = round(forecast_vel, 2)

        # Confidence level based on observation density
        if active_days_60d >= 18:
            confidence = "HIGH"
        elif active_days_60d >= 6:
            confidence = "MEDIUM"
        elif u90 > 0:
            confidence = "LOW"
        else:
            confidence = "NONE"

        # Unit conversion for Factory Kg / Ltr Burn Rate
        u_low = unit.strip().lower()
        closing_kg = 0.0
        daily_burn_kg = 0.0
        if u_low in ("kg", "kgs"):
            closing_kg = closing
            daily_burn_kg = forecast_vel
            total_daily_burn_kg += max(0.0, forecast_vel)
        elif u_low in ("ltr", "ltrs", "liter", "liters"):
            total_daily_burn_ltr += max(0.0, forecast_vel)
        elif u_low in ("bag", "bags") and per_bag > 0 and group_name in _COMPOUNDING_MASS_GROUPS:
            closing_kg = closing * per_bag
            daily_burn_kg = forecast_vel * per_bag
            total_daily_burn_kg += max(0.0, daily_burn_kg)

        # Statistical Lead-Time Safety Stock (95% service level)
        lead_days = _GROUP_LEAD_TIMES.get(group_name, 7)
        if forecast_vel > 0:
            stat_safety = (forecast_vel * lead_days) + (1.65 * sigma_daily * math.sqrt(lead_days))
            if demand_pattern == "BATCH" and avg_batch_size > 0:
                stat_safety = max(stat_safety, avg_batch_size * 1.25)
            dynamic_safety_stock = round(max(min_stock, stat_safety), 1)
        else:
            dynamic_safety_stock = round(min_stock, 1)

        batches_remaining = (
            round(closing / avg_batch_size, 1)
            if avg_batch_size > 0 and closing > 0 and demand_pattern in ("BATCH", "INTERMITTENT")
            else None
        )

        # Calendar & active operating days remaining
        is_negative_anomaly = closing < 0
        if is_negative_anomaly:
            days_left = 0.0
            op_days_left = 0.0
            run_out_date = "Ledger Negative (Audit)"
        elif forecast_vel > 0:
            days_left = round(closing / forecast_vel, 1)
            op_days_left = round(closing / active_day_burn, 1) if active_day_burn > 0 else days_left
            if days_left <= 365:
                run_out_date = (today + dt.timedelta(days=max(0, int(round(days_left))))).strftime("%d %b %Y")
            else:
                run_out_date = "365+ days"
        else:
            days_left = None
            op_days_left = None
            run_out_date = "No Demand (90d)" if closing > 0 else "Dormant (0 Stock)"

        # Smart Status Classification, Risk Score (0-100), Reorder Recommendation & Reason
        has_recent_30 = u30 > 0
        has_demand_90 = (u90 > 0) or (min_stock > 0)
        rec_reorder = 0
        risk_score = 0

        if is_negative_anomaly:
            anomaly_count += 1
            critical_count += 1
            status_label = "NEGATIVE STOCK"
            status_color = "#b91c1c"
            risk_score = 98 if has_recent_30 else 72
            target_cover = max(dynamic_safety_stock * 1.8, forecast_vel * 25, avg_batch_size * 2)
            rec_reorder = _round_reorder_qty(target_cover, unit) if has_demand_90 else 0
            risk_reason = (
                f"Negative ledger ({closing:.1f} {unit}) with {active_days_30d} active usage days "
                f"({u30:.1f} {unit} used vs {r30:.1f} {unit} GRN in 30d). Verify unposted purchase bills & replenish."
            )
        elif not has_demand_90 and closing >= 0:
            dormant_count += 1
            status_label = "DORMANT"
            status_color = "#64748b"
            trend = "DORMANT"
            risk_score = 0
            rec_reorder = 0
            if last_used_date:
                risk_reason = f"Zero consumption in last 90 days (last used {last_used_date.strftime('%d %b %Y')}). Excluded from stoppage risk."
            else:
                risk_reason = "No consumption history on record. Dormant / spare catalog item."
        elif closing == 0:
            critical_count += 1
            status_label = "OUT OF STOCK"
            status_color = "#dc2626"
            risk_score = 100 if has_recent_30 else 68
            target_cover = max(dynamic_safety_stock * 1.8, forecast_vel * 25, avg_batch_size * 2, min_stock * 1.5)
            rec_reorder = _round_reorder_qty(target_cover, unit)
            if has_recent_30:
                risk_reason = (
                    f"Stock exhausted (0 {unit} left) on active line: {u30:.1f} {unit} used in 30d "
                    f"({u7:.1f} {unit} in last 7d, avg {forecast_vel:.2f} {unit}/d)."
                )
            else:
                risk_reason = (
                    f"Zero stock with historical demand (last used {last_used_date.strftime('%d %b %Y') if last_used_date else 'earlier'}; "
                    f"{u90:.1f} {unit} in 90d)."
                )
        else:
            # Active/occasional material with positive stock
            low_batch_crit = (batches_remaining is not None and batches_remaining < 1.5 and has_recent_30)
            low_batch_warn = (batches_remaining is not None and batches_remaining < 3.0 and has_recent_30)
            below_manual_min = (min_stock > 0 and closing <= min_stock and has_recent_30)
            below_half_safety = (dynamic_safety_stock > 0 and closing <= dynamic_safety_stock * 0.55 and has_recent_30)
            below_safety = (dynamic_safety_stock > 0 and closing <= dynamic_safety_stock and has_recent_30)

            d_eff = days_left if days_left is not None else 999.0

            if d_eff <= 7.0 or low_batch_crit or below_manual_min or below_half_safety:
                critical_count += 1
                status_label = "CRITICAL"
                status_color = "#dc2626"
                risk_score = min(97, int(92 - min(d_eff, 10.0) * 2.5 + (6 if trend == "ACCELERATING" else 0)))
                target_cover = max(dynamic_safety_stock * 1.8, forecast_vel * 28, avg_batch_size * 3, min_stock * 1.5)
                rec_reorder = _round_reorder_qty(max(0.0, target_cover - closing), unit)
                parts = [f"~{d_eff:.1f}d cal cover ({op_days_left:.1f} op days)"]
                if batches_remaining is not None:
                    parts.append(f"~{batches_remaining:.1f} batches left (avg {avg_batch_size:.1f} {unit}/run)")
                if trend == "ACCELERATING":
                    parts.append(f"7d burn surged +{trend_pct:.0f}%")
                if below_manual_min:
                    parts.append(f"below min limit {min_stock:.0f}")
                risk_reason = f"Immediate procurement needed: {', '.join(parts)}."
            elif d_eff <= 15.0 or low_batch_warn or below_safety:
                low_count += 1
                status_label = "LOW BUFFER"
                status_color = "#d97706"
                risk_score = min(74, max(45, int(74 - min(d_eff, 20.0) * 1.3 + (5 if trend == "ACCELERATING" else 0))))
                target_cover = max(dynamic_safety_stock * 1.6, forecast_vel * 25, avg_batch_size * 3, min_stock * 1.4)
                rec_reorder = _round_reorder_qty(max(0.0, target_cover - closing), unit)
                if demand_pattern == "BATCH":
                    risk_reason = (
                        f"Batch buffer tightening: {closing:.1f} {unit} covers ~{batches_remaining:.1f} mixing batches "
                        f"(~{d_eff:.1f}d @ {forecast_vel:.2f}/d; 7d draw {u7:.1f} {unit}). Schedule PO within lead time ({lead_days}d)."
                    )
                else:
                    risk_reason = (
                        f"Approaching safety threshold ({dynamic_safety_stock:.1f} {unit}): ~{d_eff:.1f}d cover "
                        f"at {forecast_vel:.2f} {unit}/d ({active_days_30d} active days, LT {lead_days}d)."
                    )
            elif d_eff > 90.0 and closing > max(dynamic_safety_stock * 3.0, 20.0):
                overstocked_count += 1
                status_label = "OVERSTOCKED"
                status_color = "#2563eb"
                risk_score = 12
                rec_reorder = 0
                if not has_recent_30:
                    risk_reason = (
                        f"Slow/occasional item ({u30:.1f} {unit} in 30d, {u90:.1f} in 90d): "
                        f"holding {closing:.1f} {unit} (>90d supply). Hold new purchases."
                    )
                else:
                    risk_reason = (
                        f"Excess stock: ~{int(d_eff)}d supply on floor vs {forecast_vel:.2f} {unit}/d burn. "
                        f"Pause reorders to free working capital."
                    )
            else:
                healthy_count += 1
                status_label = "HEALTHY"
                status_color = "#16a34a"
                risk_score = max(15, min(42, int(45 - min(d_eff, 60.0) * 0.45)))
                rec_reorder = 0
                if not has_recent_30:
                    risk_reason = (
                        f"Healthy occasional reserve: {closing:.1f} {unit} on hand ({u90:.1f} used in 90d, "
                        f"last draw {last_used_date.strftime('%d %b') if last_used_date else 'N/A'})."
                    )
                else:
                    risk_reason = (
                        f"Balanced supply (~{d_eff:.1f}d cover, ~{op_days_left:.1f} op days) vs {dynamic_safety_stock:.1f} {unit} safety floor; "
                        f"trend {trend.lower()} ({trend_pct:+.0f}% 7d vs 30d)."
                    )

        po_cost = round(rec_reorder * rate, 2) if (rec_reorder > 0 and rate > 0) else 0.0
        if status_label in ("OUT OF STOCK", "CRITICAL", "LOW BUFFER", "NEGATIVE STOCK"):
            estimated_urgent_po_cost += po_cost

        forecast_list.append({
            "material_id": mid,
            "material_name": mat.name,
            "group_name": group_name,
            "unit": unit,
            "per_bag": per_bag,
            "closing_stock": round(closing, 2),
            "closing_kg": round(closing_kg, 1) if closing_kg else None,
            "minimum_stock": round(min_stock, 2),
            "dynamic_safety_stock": dynamic_safety_stock,
            "lead_time_days": lead_days,
            "daily_velocity": forecast_vel,
            "daily_burn_kg": round(daily_burn_kg, 1) if daily_burn_kg else None,
            "velocity_7d": round(vel_7d, 2),
            "velocity_14d": round(vel_14d, 2),
            "velocity_30d": round(vel_30d, 2),
            "velocity_60d": round(vel_60d, 2),
            "active_day_burn": round(active_day_burn, 2),
            "max_single_day_30d": round(max_single_day_30d, 2),
            "sigma_daily": round(sigma_daily, 2),
            "cv": round(cv, 2),
            "confidence": confidence,
            "trend": trend,
            "trend_pct": trend_pct,
            "demand_pattern": demand_pattern,
            "avg_batch_size": round(avg_batch_size, 1) if avg_batch_size else None,
            "batches_remaining": batches_remaining,
            "consumption_7d": round(u7, 2),
            "consumption_30d": round(u30, 2),
            "consumption_60d": round(u60, 2),
            "consumption_90d": round(u90, 2),
            "received_30d": round(r30, 2),
            "active_days_30d": active_days_30d,
            "total_op_days_30d": n_factory_op_30d,
            "days_left": days_left,
            "op_days_left": op_days_left,
            "run_out_date": run_out_date,
            "last_used_date": str(last_used_date) if last_used_date else None,
            "last_inward_date": str(last_inward_date) if last_inward_date else None,
            "last_entry_date": str(last_entry_d) if last_entry_d else None,
            "days_since_last_used": days_since_last_used,
            "is_negative_anomaly": is_negative_anomaly,
            "status": status_label,
            "status_color": status_color,
            "risk_score": risk_score,
            "risk_reason": risk_reason,
            "recommended_reorder": rec_reorder,
            "recommended_po_cost": po_cost,
            "effective_rate": round(rate, 2),
            "valuation": round(item_val, 2),
        })

    status_rank = {
        "OUT OF STOCK": 0,
        "NEGATIVE STOCK": 1,
        "CRITICAL": 2,
        "LOW BUFFER": 3,
        "HEALTHY": 4,
        "OVERSTOCKED": 5,
        "DORMANT": 6,
    }
    forecast_list.sort(
        key=lambda x: (
            status_rank.get(x["status"], 9),
            -x["risk_score"],
            x["days_left"] if x["days_left"] is not None else 9999,
            x["material_name"],
        )
    )

    # Executive AI Digest built from real signals
    urgent_actions = [
        {
            "material_name": x["material_name"],
            "status": x["status"],
            "days_left": x["days_left"],
            "recommended_reorder": x["recommended_reorder"],
            "unit": x["unit"],
            "reason": x["risk_reason"],
        }
        for x in forecast_list
        if x["status"] in ("OUT OF STOCK", "CRITICAL")
    ][:6]

    anomaly_alerts = [
        f"{x['material_name']}: closing {x['closing_stock']} {x['unit']} ({x['consumption_30d']} used vs {x['received_30d']} GRN in 30d)"
        for x in forecast_list
        if x["is_negative_anomaly"]
    ]

    accelerating_watch = [
        {
            "material_name": x["material_name"],
            "unit": x["unit"],
            "trend_pct": x["trend_pct"],
            "velocity_7d": x["velocity_7d"],
            "velocity_30d": x["velocity_30d"],
            "days_left": x["days_left"],
        }
        for x in sorted(
            [i for i in forecast_list if i["trend"] == "ACCELERATING" and i["consumption_7d"] > 0],
            key=lambda z: -z["trend_pct"],
        )[:5]
    ]

    headlines = []
    if critical_count > 0:
        top_names = ", ".join(
            [x["material_name"] for x in forecast_list if x["status"] in ("OUT OF STOCK", "CRITICAL", "NEGATIVE STOCK")][:3]
        )
        headlines.append(f"{critical_count} active critical risks detected (top priority: {top_names}).")
    else:
        headlines.append("No active critical material shortages in the next 7 days.")
    if anomaly_alerts:
        headlines.append(f"{len(anomaly_alerts)} negative stock ledger anomaly item(s) need GRN/inward verification.")
    if data_lag_days > 0:
        headlines.append(f"Daily burn telemetry anchored to full sheet on {anchor_date.strftime('%d %b %Y')} ({data_lag_days}d sheet lag handled cleanly; {n_factory_op_30d} active factory days in 30d).")
    else:
        headlines.append(f"Daily burn telemetry live as of {anchor_date.strftime('%d %b %Y')} ({n_factory_op_30d} active factory days in 30d).")
    if dormant_count > 0:
        headlines.append(f"{dormant_count} zero-demand/dormant items isolated so they no longer trigger false Critical alerts.")

    return {
        "forecast": forecast_list,
        "kpis": {
            "total_inventory_value": round(total_inventory_val, 2),
            "critical_count": critical_count,
            "low_count": low_count,
            "healthy_count": healthy_count,
            "overstocked_count": overstocked_count,
            "dormant_count": dormant_count,
            "anomaly_count": anomaly_count,
            "total_materials": len(materials),
            "anchor_date": str(anchor_date),
            "latest_entry_date": str(latest_entry_date),
            "data_lag_days": data_lag_days,
            "factory_op_days_30d": n_factory_op_30d,
            "total_daily_burn_kg": round(total_daily_burn_kg, 1),
            "total_daily_burn_ltr": round(total_daily_burn_ltr, 1),
            "estimated_urgent_po_cost": round(estimated_urgent_po_cost, 2),
            "ai_summary": {
                "headlines": headlines,
                "urgent_actions": urgent_actions,
                "anomaly_alerts": anomaly_alerts,
                "accelerating_watch": accelerating_watch,
            },
        },
    }


@api_view(["GET"])
@permission_classes([AllowAny])
def stock_forecast_view(request):
    """GET: Adaptive multi-horizon burn velocity, statistical safety buffer, and risk analytics."""
    return Response(_compute_intelligent_forecast())


@api_view(["POST"])
@permission_classes([AllowAny])
def stock_forecast_ai_brief_view(request):
    """POST: Gemini-powered Procurement & Stoppage Strategist brief grounded in live forecast telemetry."""
    import json
    data = _compute_intelligent_forecast()
    kpis = data["kpis"]
    items = data["forecast"]

    question = (request.data.get("question") or "").strip() if hasattr(request, "data") else ""
    focus = (request.data.get("focus") or "ALL").strip().upper() if hasattr(request, "data") else "ALL"

    # Compress only relevant active/watch/overstocked items to keep prompt fast & sharp
    risk_items = [
        {
            "name": x["material_name"],
            "group": x["group_name"],
            "unit": x["unit"],
            "status": x["status"],
            "closing": x["closing_stock"],
            "vel_7d": x["velocity_7d"],
            "vel_30d": x["velocity_30d"],
            "ewma_vel": x["daily_velocity"],
            "active_days_30d": x["active_days_30d"],
            "days_left": x["days_left"],
            "op_days_left": x["op_days_left"],
            "safety_buf": x["dynamic_safety_stock"],
            "batches_left": x["batches_remaining"],
            "trend": f"{x['trend']} ({x['trend_pct']:+.0f}%)",
            "rec_po": f"{x['recommended_reorder']} {x['unit']}",
            "po_cost": x["recommended_po_cost"],
            "note": x["risk_reason"],
        }
        for x in items
        if x["status"] != "DORMANT"
    ]
    if focus == "CRITICAL":
        selected = [i for i in risk_items if i["status"] in ("OUT OF STOCK", "NEGATIVE STOCK", "CRITICAL", "LOW BUFFER")]
    elif focus == "OVERSTOCK":
        selected = [i for i in risk_items if i["status"] in ("OVERSTOCKED", "HEALTHY")][:20]
    elif focus == "ANOMALY":
        selected = [i for i in risk_items if i["status"] == "NEGATIVE STOCK" or "ACCELERATING" in i["trend"]]
    else:
        selected = risk_items[:28]

    def _fallback_brief():
        crit_lines = [
            f"- **{x['material_name']}** ({x['status']}): Closing `{x['closing_stock']} {x['unit']}`, EWMA burn `{x['daily_velocity']}/d`, ~`{x['days_left']}d` left -> Order **+{x['recommended_reorder']} {x['unit']}**"
            for x in items if x["status"] in ("OUT OF STOCK", "NEGATIVE STOCK", "CRITICAL")
        ][:8]
        low_lines = [
            f"- **{x['material_name']}**: ~`{x['days_left']}d` left (`{x['closing_stock']} {x['unit']}`, safety `{x['dynamic_safety_stock']}`) -> Plan **+{x['recommended_reorder']} {x['unit']}**"
            for x in items if x["status"] == "LOW BUFFER"
        ][:8]
        over_lines = [
            f"- **{x['material_name']}**: `{x['closing_stock']} {x['unit']}` (~`{x['days_left']}d` cover) — pause purchasing."
            for x in items if x["status"] == "OVERSTOCKED"
        ][:5]
        md = (
            f"### AI Supply Chain Risk Brief (Anchor: {kpis['anchor_date']})\n\n"
            f"**Plant Burn:** `{kpis['total_daily_burn_kg']:,.1f} Kg/day` + `{kpis['total_daily_burn_ltr']:,.1f} Ltr/day` across `{kpis['factory_op_days_30d']}` operating days.\n\n"
            f"#### 1. Immediate Stoppage & Ledger Alerts ({kpis['critical_count']})\n"
            + ("\n".join(crit_lines) if crit_lines else "- None.")
            + f"\n\n#### 2. Low Buffer — Schedule PO This Week ({kpis['low_count']})\n"
            + ("\n".join(low_lines) if low_lines else "- None.")
            + (f"\n\n#### 3. Working-Capital Overstock Hold ({kpis['overstocked_count']})\n" + "\n".join(over_lines) if over_lines else "")
        )
        return md

    try:
        import google.generativeai as genai
        from ai_agent.views import _get_effective_ai_config

        cfg = _get_effective_ai_config()
        api_key = cfg.get("api_key", "")
        if not api_key:
            return Response({"brief": _fallback_brief(), "source": "algorithmic", "model": "deterministic-v2"})

        genai.configure(api_key=api_key)
        sys_prompt = (
            "You are the Chief Supply Chain & Procurement AI Strategist for Radhu Industries (Cycle Tyres, Auto Tyres, Cycle Tubes compounding plant in India).\n"
            "Analyze the live EWMA + statistical safety-stock raw material telemetry JSON provided and give crisp, practical factory guidance in clear Hinglish/English with exact numbers.\n"
            "Structure your answer concisely with headings:\n"
            "1) Immediate Action Today (Out-of-stock active items & Critical <7d items with exact PO qty)\n"
            "2) Ledger Data Audits (Negative closing balances where GRN/Inward bill entry is missing — do NOT blindly order without checking store receipt!)\n"
            "3) Low Buffer & Accelerating Demand Watchlist (items surging 7d vs 30d or low batch counts)\n"
            "4) Cash-Saving Hold List (Overstocked items to pause purchasing)\n"
            "Keep numbers strictly faithful to the JSON. Do not invent suppliers or rates not shown."
        )
        user_msg = (
            f"Anchor Full Sheet Date: {kpis['anchor_date']} (data lag: {kpis['data_lag_days']}d), "
            f"Active Factory Days (30d): {kpis['factory_op_days_30d']}, "
            f"Factory Burn: {kpis['total_daily_burn_kg']} Kg/day + {kpis['total_daily_burn_ltr']} Ltr/day, "
            f"Counts: Critical={kpis['critical_count']}, Low={kpis['low_count']}, Healthy={kpis['healthy_count']}, "
            f"Overstocked={kpis['overstocked_count']}, Dormant_Excluded={kpis['dormant_count']}, Negative_Anomalies={kpis['anomaly_count']}.\n"
            f"Focus: {focus}\n"
            f"User Question: {question or 'Give complete actionable procurement & stoppage prevention plan for today and next 15 days.'}\n\n"
            f"Telemetry JSON:\n{json.dumps(selected, ensure_ascii=False)}"
        )

        candidates = []
        for m in ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.5-flash", cfg.get("fallback_model"), "gemini-3.6-flash"]:
            if m and m not in candidates and "3.8" not in m and "3.7" not in m:
                candidates.append(m)

        for model_name in candidates:
            try:
                model = genai.GenerativeModel(
                    model_name=model_name,
                    system_instruction=sys_prompt,
                    generation_config={"temperature": 0.2},
                )
                resp = model.generate_content(user_msg, request_options={"timeout": 12})
                if resp and getattr(resp, "text", None):
                    return Response({
                        "brief": resp.text,
                        "source": "gemini",
                        "model": model_name,
                        "kpis": kpis,
                    })
            except Exception:
                continue

        return Response({"brief": _fallback_brief(), "source": "algorithmic_fallback", "model": "deterministic-v2", "kpis": kpis})
    except Exception:
        return Response({"brief": _fallback_brief(), "source": "algorithmic_fallback", "model": "deterministic-v2", "kpis": kpis})


@api_view(["GET"])

@permission_classes([AllowAny])

def material_passbook_view(request, pk):

    """

    Bank-statement style passbook ledger for a single material.

    GET /api/rawmaterial/materials/<pk>/passbook/?from_date=&to_date=

    """

    try:

        mat = Material.objects.select_related("group").get(pk=pk)

    except Material.DoesNotExist:

        return Response({"error": "Material not found"}, status=status.HTTP_404_NOT_FOUND)



    # Ensure this material's ledger is freshly recalculated

    StockEntry.recalculate_ledger(mat.id, from_date="2026-11-01")



    qs = StockEntry.objects.filter(material=mat).order_by("date", "id")

    from_date = request.GET.get("from_date")

    to_date = request.GET.get("to_date")

    if from_date:

        qs = qs.filter(date__gte=from_date)

    if to_date:

        qs = qs.filter(date__lte=to_date)



    rows = []

    total_inward = 0.0

    total_outward = 0.0

    total_purchase_cost = 0.0



    for e in qs:

        recv = float(e.received_quantity)

        used = float(e.used_quantity)

        cost = float(e.total_cost)

        total_inward += recv

        total_outward += used

        total_purchase_cost += cost



        particulars = []

        if recv > 0:

            if e.supplier_name:

                particulars.append(f"Inward from {e.supplier_name}")

            else:

                particulars.append("Material Purchase Inward")

            if e.bill_challan_no:

                particulars.append(f"Challan #{e.bill_challan_no}")

        if used > 0:

            particulars.append("Plant Mixing Consumption")

        if not particulars:

            particulars.append("Daily Stock Reconciliation")



        rows.append({

            "id": e.id,

            "date": str(e.date),

            "particulars": " • ".join(particulars),

            "supplier_name": e.supplier_name or "",

            "bill_challan_no": e.bill_challan_no or "",

            "vehicle_no": e.vehicle_no or "",

            "opening": float(e.opening),

            "received": recv,

            "rate": float(e.rate_per_unit or 0),

            "cost": cost,

            "used": used,

            "closing": float(e.closing),

            "notes": e.notes or "",

            "received_by": e.received_by or "",

        })
    last_entry = StockEntry.objects.filter(material=mat).order_by("-date", "-id").first()
    curr_stock = float(last_entry.closing) if last_entry else 0.0

    if rows:
        opening_balance = rows[0]["opening"]
        closing_balance = rows[-1]["closing"]
    elif from_date:
        prev_entry = StockEntry.objects.filter(material=mat, date__lt=from_date).order_by("-date", "-id").first()
        opening_balance = float(prev_entry.closing) if prev_entry else 0.0
        closing_balance = opening_balance
    else:
        opening_balance = 0.0
        closing_balance = curr_stock

    summary_payload = {
        "opening_balance": round(opening_balance, 2),
        "total_inward": round(total_inward, 2),
        "total_used": round(total_outward, 2),
        "total_outward": round(total_outward, 2),
        "closing_balance": round(closing_balance, 2),
        "total_purchase_cost": round(total_purchase_cost, 2),
        "entries_count": len(rows),
    }

    return Response({
        "material": {
            "id": mat.id,
            "name": mat.name,
            "group_name": mat.group.name,
            "unit": mat.unit,
            "minimum_stock": float(mat.minimum_stock),
            "standard_rate": float(mat.standard_rate or 0),
            "current_stock": curr_stock,
        },
        "transactions": rows,
        "summary": summary_payload,
        "totals": summary_payload,
    })





@api_view(["GET"])

@permission_classes([AllowAny])

def material_passbook_excel(request, pk):

    """

    Download Excel passbook statement for a single material.

    """

    from openpyxl import Workbook

    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

    from openpyxl.utils import get_column_letter



    try:

        mat = Material.objects.select_related("group").get(pk=pk)

    except Material.DoesNotExist:

        return Response({"error": "Material not found"}, status=status.HTTP_404_NOT_FOUND)



    StockEntry.recalculate_ledger(mat.id, from_date="2026-11-01")



    wb = Workbook()

    ws = wb.active

    ws.title = f"Passbook_{mat.name[:20]}"



    ws.merge_cells("A1:I1")

    title_cell = ws["A1"]

    title_cell.value = f"RADHU INDUSTRIES — RAW MATERIAL PASSBOOK: {mat.name.upper()} ({mat.unit})"

    title_cell.font = Font(size=14, bold=True, color="FFFFFF")

    title_cell.fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")

    title_cell.alignment = Alignment(horizontal="center", vertical="center")

    ws.row_dimensions[1].height = 36



    ws.merge_cells("A2:I2")

    ws["A2"] = f"Category: {mat.group.name} | Unit: {mat.unit} | Min Stock: {mat.minimum_stock} | Standard Rate: Rs {mat.standard_rate}"

    ws["A2"].font = Font(size=10, italic=True, color="475569")

    ws["A2"].alignment = Alignment(horizontal="center", vertical="center")



    headers = ["Date", "Particulars / Description", "Supplier", "Challan / Bill", "Opening", "Inward (+)", "Rate (Rs)", "Outward (-)", "Closing Balance"]

    ws.append([])

    ws.append(headers)

    ws.row_dimensions[4].height = 24



    for col_idx in range(1, len(headers) + 1):

        cell = ws.cell(row=4, column=col_idx)

        cell.font = Font(bold=True, color="FFFFFF")

        cell.fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")

        cell.alignment = Alignment(horizontal="center" if col_idx == 1 else "left")



    qs = StockEntry.objects.filter(material=mat).order_by("date", "id")

    for e in qs:

        recv = float(e.received_quantity)

        used = float(e.used_quantity)

        particulars = f"Inward from {e.supplier_name}" if recv > 0 and e.supplier_name else ("Purchase Inward" if recv > 0 else ("Factory Mixing Used" if used > 0 else "Reconciliation"))

        ws.append([

            str(e.date),

            particulars,

            e.supplier_name or "-",

            e.bill_challan_no or "-",

            float(e.opening),

            recv if recv > 0 else "-",

            float(e.rate_per_unit) if e.rate_per_unit > 0 else "-",

            used if used > 0 else "-",

            float(e.closing),

        ])



    for col_idx, col in enumerate(ws.columns, 1):

        col_letter = get_column_letter(col_idx)

        data_cells = [cell for cell in col[3:] if cell.value is not None]

        max_len = max((len(str(c.value)) for c in data_cells), default=10)

        ws.column_dimensions[col_letter].width = max(max_len + 4, 13)



    response = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    response["Content-Disposition"] = f'attachment; filename="Passbook_{mat.name.replace(" ", "_")}.xlsx"'

    wb.save(response)

    return response





# ─── Dual-Column Daily Stock Sheet (Matching Factory Closing Stock Excel) ─────



LEFT_SECTIONS = [

    "Rubbers",

    "Chemical & Carbon",

    "Processing Oils"

]



RIGHT_SECTIONS = [

    "Fillers",

    "Other Main",

    "Tube Valve",

    "Boiler",

    "Engineering",

    "Miscellaneous"

]





@api_view(["GET", "POST"])

@permission_classes([AllowAny])

def daily_stock_sheet_view(request):

    """

    GET: Returns complete factory daily closing stock sheet organized in Left/Right columns.

    POST: Bulk saves/updates all items for the specified date in 1 click.

    """

    if request.method == "GET":

        date_str = request.GET.get("date")

        all_dates_raw = list(

            StockEntry.objects.values_list("date", flat=True).distinct().order_by("-date")

        )

        all_dates = [str(d) for d in all_dates_raw]



        if date_str:

            try:

                target_date = datetime.date.fromisoformat(date_str)

            except ValueError:

                return Response({"error": "Invalid date format"}, status=status.HTTP_400_BAD_REQUEST)

        else:

            target_date = all_dates_raw[0] if all_dates_raw else datetime.date.today()



        prev_dates = [d for d in all_dates_raw if d < target_date]

        next_dates = [d for d in all_dates_raw if d > target_date]

        prev_date_str = str(prev_dates[0]) if prev_dates else None

        next_date_str = str(next_dates[-1]) if next_dates else None



        groups_qs = MaterialGroup.objects.prefetch_related("materials").all()

        groups_dict = {g.name: g for g in groups_qs}



        today_entries = {e.material_id: e for e in StockEntry.objects.filter(date=target_date)}

        is_saved = len(today_entries) > 0



        tot_opening = 0.0

        tot_received = 0.0

        tot_used = 0.0

        tot_closing = 0.0

        tot_kg = 0.0

        tot_val = 0.0



        def build_section(group_name):

            nonlocal tot_opening, tot_received, tot_used, tot_closing, tot_kg, tot_val

            grp = groups_dict.get(group_name)

            if not grp:

                return {"group_name": group_name, "items": []}



            items = []

            for sno, mat in enumerate(grp.materials.all().order_by("id"), 1):

                entry = today_entries.get(mat.id)

                if entry:

                    opening = float(entry.opening)

                    received = float(entry.received_quantity)

                    used = float(entry.used_quantity)

                    closing = float(entry.closing)

                    rate = float(entry.rate_per_unit or mat.standard_rate or 0)

                    supplier = entry.supplier_name or ""

                    challan = entry.bill_challan_no or ""

                    notes = entry.notes or ""

                else:

                    prev_e = StockEntry.objects.filter(material=mat, date__lt=target_date).order_by("-date").first()

                    opening = float(prev_e.closing) if prev_e else 0.0

                    received = 0.0

                    used = 0.0

                    closing = opening

                    rate = float(mat.standard_rate or 0)

                    supplier = ""

                    challan = ""

                    notes = ""



                per_bag = float(mat.per_bag or 0)

                if per_bag > 0:

                    item_kg = round(closing * per_bag, 2)

                elif mat.unit.lower() == "kg":

                    item_kg = round(closing, 2)

                else:

                    item_kg = 0.0



                item_val = max(0.0, closing * rate) if rate > 0 else 0.0



                tot_opening += opening

                tot_received += received

                tot_used += used

                tot_closing += closing

                tot_kg += item_kg

                tot_val += item_val



                items.append({

                    "sno": sno,

                    "material_id": mat.id,

                    "material_name": mat.name,

                    "unit": mat.unit,

                    "per_bag": per_bag,

                    "opening": opening,

                    "received_quantity": received,

                    "used_quantity": used,

                    "closing": closing,

                    "total_kg": item_kg,

                    "rate_per_unit": rate,

                    "supplier_name": supplier,

                    "bill_challan_no": challan,

                    "notes": notes,

                })

            return {"group_name": group_name, "items": items}



        left_data = [build_section(gn) for gn in LEFT_SECTIONS]

        right_data = [build_section(gn) for gn in RIGHT_SECTIONS]



        total_mats_cnt = sum(len(s["items"]) for s in left_data + right_data)



        return Response({

            "date": str(target_date),

            "is_saved": is_saved,

            "previous_date": prev_date_str,

            "next_date": next_date_str,

            "available_dates": all_dates,

            "kpis": {

                "total_materials": total_mats_cnt,

                "total_opening": round(tot_opening, 2),

                "total_received": round(tot_received, 2),

                "total_used": round(tot_used, 2),

                "total_closing": round(tot_closing, 2),

                "total_kg": round(tot_kg, 2),

                "total_valuation": round(tot_val, 2),

            },

            "left_sections": left_data,

            "right_sections": right_data,

        })



    # POST - Save daily sheet

    date_str = request.data.get("date")

    items_data = request.data.get("items", [])



    if not date_str or not isinstance(items_data, list):

        return Response({"error": "date and items array required"}, status=status.HTTP_400_BAD_REQUEST)



    try:

        entry_date = datetime.date.fromisoformat(date_str)

    except ValueError:

        return Response({"error": "Invalid date format"}, status=status.HTTP_400_BAD_REQUEST)



    saved_count = 0

    affected_materials = set()

    for it in items_data:

        mat_id = it.get("material_id")

        if not mat_id:

            continue

        try:

            mat = Material.objects.get(pk=mat_id)

        except Material.DoesNotExist:

            continue



        prev_e = StockEntry.objects.filter(material=mat, date__lt=entry_date).order_by("-date").first()

        opening = prev_e.closing if prev_e else Decimal("0.00")



        if "closing" in it and it.get("closing") is not None and not it.get("received_quantity") and not it.get("used_quantity"):

            target_closing = Decimal(str(it["closing"]))

            if target_closing < opening:

                recv = Decimal("0.00")

                used = opening - target_closing

            else:

                recv = target_closing - opening

                used = Decimal("0.00")

            closing = target_closing

        else:

            recv = Decimal(str(it.get("received_quantity") or 0))

            used = Decimal(str(it.get("used_quantity") or 0))

            closing = opening + recv - used



        rate = Decimal(str(it.get("rate_per_unit") or 0))



        cost = rate * recv if rate and recv else Decimal("0")

        StockEntry.objects.update_or_create(

            material=mat,

            date=entry_date,

            defaults={

                "opening": opening,

                "received_quantity": recv,

                "used_quantity": used,

                "closing": closing,

                "rate_per_unit": rate,

                "total_cost": cost,

                "supplier_name": it.get("supplier_name", ""),

                "bill_challan_no": it.get("bill_challan_no", ""),

                "notes": it.get("notes", ""),

            }

        )

        saved_count += 1

        affected_materials.add(mat.id)



    for m_id in affected_materials:

        StockEntry.recalculate_ledger(m_id, from_date=entry_date)



    return Response({

        "ok": True,

        "saved_count": saved_count,

        "message": f"Daily stock sheet for {entry_date} successfully saved with {saved_count} items."

    })





@api_view(["GET"])

@permission_classes([AllowAny])

def daily_stock_sheet_excel(request):

    """

    Download Excel sheet for any date matching the factory closing stock layout.

    """

    from openpyxl import Workbook

    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

    from openpyxl.utils import get_column_letter



    date_str = request.GET.get("date")

    if date_str:

        try:

            target_date = datetime.date.fromisoformat(date_str)

        except ValueError:

            target_date = datetime.date.today()

    else:

        last = StockEntry.objects.order_by("-date").first()

        target_date = last.date if last else datetime.date.today()



    wb = Workbook()

    ws = wb.active

    ws.title = str(target_date.strftime("%d.%m.%Y"))



    font_title = Font(name="Calibri", size=13, bold=True)

    font_sec = Font(name="Calibri", size=10, bold=True)

    font_hdr = Font(name="Calibri", size=10, bold=True)

    font_data = Font(name="Calibri", size=10)



    fill_sec = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")



    thin_border = Border(

        left=Side(style="thin", color="CBD5E1"),

        right=Side(style="thin", color="CBD5E1"),

        top=Side(style="thin", color="CBD5E1"),

        bottom=Side(style="thin", color="CBD5E1"),

    )



    # Row 1: Title & Date

    ws.merge_cells("B1:F1")

    ws["B1"] = "Raw Materials Stock Position"

    ws["B1"].font = font_title

    ws["B1"].alignment = Alignment(horizontal="center", vertical="center")



    ws.merge_cells("H1:L1")

    ws["H1"] = f"Date : {target_date.strftime('%d /%m/%Y')}"

    ws["H1"].font = font_title

    ws["H1"].alignment = Alignment(horizontal="center", vertical="center")

    ws.row_dimensions[1].height = 25



    # Build Left & Right Data

    groups_qs = MaterialGroup.objects.prefetch_related("materials").all()

    groups_dict = {g.name: g for g in groups_qs}

    today_entries = {e.material_id: e for e in StockEntry.objects.filter(date=target_date)}



    def get_group_rows(group_name):

        grp = groups_dict.get(group_name)

        if not grp:

            return []

        rows = []

        for sno, mat in enumerate(grp.materials.all().order_by("id"), 1):

            e = today_entries.get(mat.id)

            if e:

                qty = float(e.closing)

            else:

                prev_e = StockEntry.objects.filter(material=mat, date__lt=target_date).order_by("-date").first()

                qty = float(prev_e.closing) if prev_e else 0.0

            

            pb = float(mat.per_bag or 0)

            kg_val = round(qty * pb, 2) if pb > 0 else (qty if mat.unit.lower() == "kg" else 0.0)

            rows.append((sno, mat.name, qty, mat.unit, pb if pb > 0 else None, kg_val))

        return rows



    left_rows = []

    for gname in LEFT_SECTIONS:

        left_rows.append(("HEADER", gname.upper()))

        items = get_group_rows(gname)

        left_rows.extend(items)

        left_rows.append(("EMPTY", None))



    right_rows = []

    for gname in RIGHT_SECTIONS:

        right_rows.append(("HEADER", gname.upper()))

        items = get_group_rows(gname)

        right_rows.extend(items)

        right_rows.append(("EMPTY", None))



    max_len = max(len(left_rows), len(right_rows))

    curr_row = 3



    for i in range(max_len):

        l_item = left_rows[i] if i < len(left_rows) else None

        r_item = right_rows[i] if i < len(right_rows) else None



        if l_item:

            if l_item[0] == "HEADER":

                ws.cell(curr_row, 1, "")

                ws.cell(curr_row, 2, l_item[1]).font = font_sec

                ws.cell(curr_row, 3, "Qty").font = font_hdr

                ws.cell(curr_row, 4, "Unit").font = font_hdr

                ws.cell(curr_row, 5, "Per bag").font = font_hdr

                ws.cell(curr_row, 6, "Kg").font = font_hdr

                for c in range(1, 7):

                    ws.cell(curr_row, c).fill = fill_sec

                    ws.cell(curr_row, c).border = thin_border

            elif l_item[0] != "EMPTY":

                sno, name, qty, unit, pb, kg_val = l_item

                ws.cell(curr_row, 1, sno).alignment = Alignment(horizontal="center")

                ws.cell(curr_row, 2, name)

                ws.cell(curr_row, 3, qty).alignment = Alignment(horizontal="right")

                ws.cell(curr_row, 4, unit).alignment = Alignment(horizontal="center")

                ws.cell(curr_row, 5, pb if pb else "").alignment = Alignment(horizontal="right")

                ws.cell(curr_row, 6, kg_val).alignment = Alignment(horizontal="right")

                for c in range(1, 7):

                    ws.cell(curr_row, c).font = font_data

                    ws.cell(curr_row, c).border = thin_border



        if r_item:

            if r_item[0] == "HEADER":

                ws.cell(curr_row, 7, "")

                ws.cell(curr_row, 8, r_item[1]).font = font_sec

                ws.cell(curr_row, 9, "Qty").font = font_hdr

                ws.cell(curr_row, 10, "Unit").font = font_hdr

                ws.cell(curr_row, 11, "Per bag").font = font_hdr

                ws.cell(curr_row, 12, "Kg").font = font_hdr

                for c in range(7, 13):

                    ws.cell(curr_row, c).fill = fill_sec

                    ws.cell(curr_row, c).border = thin_border

            elif r_item[0] != "EMPTY":

                sno, name, qty, unit, pb, kg_val = r_item

                ws.cell(curr_row, 7, sno).alignment = Alignment(horizontal="center")

                ws.cell(curr_row, 8, name)

                ws.cell(curr_row, 9, qty).alignment = Alignment(horizontal="right")

                ws.cell(curr_row, 10, unit).alignment = Alignment(horizontal="center")

                ws.cell(curr_row, 11, pb if pb else "").alignment = Alignment(horizontal="right")

                ws.cell(curr_row, 12, kg_val).alignment = Alignment(horizontal="right")

                for c in range(7, 13):

                    ws.cell(curr_row, c).font = font_data

                    ws.cell(curr_row, c).border = thin_border



        curr_row += 1



    ws.column_dimensions["A"].width = 5

    ws.column_dimensions["B"].width = 32

    ws.column_dimensions["C"].width = 10

    ws.column_dimensions["D"].width = 8

    ws.column_dimensions["E"].width = 9

    ws.column_dimensions["F"].width = 12



    ws.column_dimensions["G"].width = 5

    ws.column_dimensions["H"].width = 32

    ws.column_dimensions["I"].width = 10

    ws.column_dimensions["J"].width = 8

    ws.column_dimensions["K"].width = 9

    ws.column_dimensions["L"].width = 12



    response = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    response["Content-Disposition"] = f'attachment; filename="closingstock_{target_date.strftime("%d_%m_%Y")}.xlsx"'

    wb.save(response)

    return response




def _parse_monthly_report_bounds(month_str, start_str, end_str):
    """Resolve (start_date, end_date, label, filename_slug) from query params."""
    import calendar
    today = datetime.date.today()

    if start_str and end_str:
        try:
            s_dt = datetime.date.fromisoformat(start_str.strip())
            e_dt = datetime.date.fromisoformat(end_str.strip())
            if s_dt > e_dt:
                s_dt, e_dt = e_dt, s_dt
            label = f"{s_dt.strftime('%d %b %Y').upper()} TO {e_dt.strftime('%d %b %Y').upper()}"
            slug = f"{s_dt.strftime('%Y-%m-%d')}_to_{e_dt.strftime('%Y-%m-%d')}"
            return s_dt, e_dt, label, slug
        except ValueError:
            pass

    target_ym = (month_str or "").strip() or f"{today.year}-{today.month:02d}"
    try:
        yr, mo = [int(p) for p in target_ym.split("-")[:2]]
        last_day = calendar.monthrange(yr, mo)[1]
        s_dt = datetime.date(yr, mo, 1)
        e_dt = datetime.date(yr, mo, last_day)
    except (ValueError, IndexError):
        last_day = calendar.monthrange(today.year, today.month)[1]
        s_dt = datetime.date(today.year, today.month, 1)
        e_dt = datetime.date(today.year, today.month, last_day)

    label = s_dt.strftime("%B %Y").upper()
    slug = s_dt.strftime("%B_%Y")
    return s_dt, e_dt, label, slug


@api_view(["GET"])
@permission_classes([AllowAny])
def monthly_report_excel_view(request):
    """
    Generate & download the 4-sheet Raw Material Monthly Report (.xlsx):
    Sheet 1: Monthly Summary (Opening, Total Inward, Total Usage, Closing, Kg, Cost)
    Sheet 2: Group Summary
    Sheet 3: Movement Only (active items with Inward > 0 or Usage > 0)
    Sheet 4: Inward Register (individual receipt/purchase transactions)
    Query params: ?month=YYYY-MM OR ?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD
    """
    from collections import OrderedDict
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    start_date, end_date, period_label, file_slug = _parse_monthly_report_bounds(
        request.GET.get("month"),
        request.GET.get("start_date"),
        request.GET.get("end_date"),
    )

    group_order = LEFT_SECTIONS + RIGHT_SECTIONS
    group_rank = {name: idx for idx, name in enumerate(group_order)}
    groups_qs = sorted(MaterialGroup.objects.all(), key=lambda g: (group_rank.get(g.name, 999), g.name))

    grouped = OrderedDict()
    total_mats = 0
    for g in groups_qs:
        items_list = []
        for m in g.materials.all().order_by("id"):
            prev = StockEntry.objects.filter(material=m, date__lt=start_date).order_by("-date", "-id").first()
            period_entries = StockEntry.objects.filter(
                material=m, date__gte=start_date, date__lte=end_date
            ).order_by("date", "id")

            if period_entries.exists():
                opening = float(period_entries.first().opening)
                agg = period_entries.aggregate(
                    inw=Sum("received_quantity"),
                    usd=Sum("used_quantity"),
                    cst=Sum("total_cost"),
                )
                inward = float(agg["inw"] or 0)
                used = float(agg["usd"] or 0)
                closing = float(period_entries.last().closing)
                total_cost = float(agg["cst"] or 0)
            else:
                opening = float(prev.closing) if prev else 0.0
                inward = 0.0
                used = 0.0
                closing = opening
                total_cost = 0.0

            items_list.append({
                "group": g.name,
                "name": m.name,
                "unit": m.unit,
                "per_bag": float(m.per_bag or 0),
                "opening": round(opening, 2),
                "inward": round(inward, 2),
                "used": round(used, 2),
                "closing": round(closing, 2),
                "total_cost": round(total_cost, 2),
            })
            total_mats += 1
        if items_list:
            grouped[g.name] = items_list

    inward_txns = []
    inw_qs = StockEntry.objects.select_related("material", "material__group").filter(
        date__gte=start_date, date__lte=end_date, received_quantity__gt=0
    ).order_by("date", "material__group__name", "material__name")
    for e in inw_qs:
        inward_txns.append({
            "date": str(e.date),
            "group": e.material.group.name,
            "material": e.material.name,
            "received_quantity": round(float(e.received_quantity), 2),
            "unit": e.material.unit,
            "rate_per_unit": round(float(e.rate_per_unit or 0), 2),
            "total_cost": round(float(e.total_cost or 0), 2),
            "supplier_name": e.supplier_name or "",
            "bill_challan_no": e.bill_challan_no or "",
            "vehicle_no": e.vehicle_no or "",
            "notes": e.notes or "",
        })

    wb = openpyxl.Workbook()

    thin = Side(border_style="thin", color="CBD5E1")
    med = Side(border_style="medium", color="94A3B8")
    border_cell = Border(left=thin, right=thin, top=thin, bottom=thin)
    border_total = Border(left=thin, right=thin, top=med, bottom=med)

    font_title = Font(name="Calibri", size=14, bold=True, color="FFFFFF")
    font_sub = Font(name="Calibri", size=10, italic=True, color="475569")
    font_hdr = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    font_grp = Font(name="Calibri", size=10, bold=True, color="0F172A")
    font_subtot = Font(name="Calibri", size=10, bold=True, color="1E293B")
    font_data = Font(name="Calibri", size=10, color="0F172A")
    font_bold = Font(name="Calibri", size=10, bold=True, color="0F172A")
    font_inw = Font(name="Calibri", size=10, bold=True, color="047857")
    font_used = Font(name="Calibri", size=10, bold=True, color="B45309")
    font_neg = Font(name="Calibri", size=10, bold=True, color="DC2626")
    font_tot = Font(name="Calibri", size=11, bold=True, color="FFFFFF")

    fill_navy = PatternFill("solid", fgColor="0F172A")
    fill_hdr = PatternFill("solid", fgColor="1E293B")
    fill_sub = PatternFill("solid", fgColor="F1F5F9")
    fill_grp = PatternFill("solid", fgColor="E0F2FE")
    fill_subtot = PatternFill("solid", fgColor="F8FAFC")
    fill_zebra = PatternFill("solid", fgColor="FCFCFD")
    fill_white = PatternFill("solid", fgColor="FFFFFF")
    fill_neg = PatternFill("solid", fgColor="FEE2E2")
    fill_inw_bg = PatternFill("solid", fgColor="ECFDF5")
    fill_used_bg = PatternFill("solid", fgColor="FFFBEB")
    fill_close_bg = PatternFill("solid", fgColor="EFF6FF")

    short_period = start_date.strftime("%b %Y")
    start_lbl = start_date.strftime("%d-%b")
    end_lbl = end_date.strftime("%d-%b")
    summary_sheet_name = f"{short_period} Summary"[:31]

    # ── SHEET 1: Monthly Summary ───────────────────────────────────────────────
    ws = wb.active
    ws.title = summary_sheet_name
    ws.views.sheetView[0].showGridLines = True

    ws.merge_cells("A1:M1")
    ws["A1"] = f"RADHU INDUSTRIES — RAW MATERIAL MONTHLY STOCK REPORT ({period_label})"
    ws["A1"].font = font_title
    ws["A1"].fill = fill_navy
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[1].height = 28

    ws.merge_cells("A2:M2")
    ws["A2"] = (
        f"Period: {start_date.strftime('%d-%b-%Y')} to {end_date.strftime('%d-%b-%Y')}  |  "
        "Formula: Closing = Opening + Total Inward - Total Usage  |  Units vary by category (Bags / Kg / Pcs)"
    )
    ws["A2"].font = font_sub
    ws["A2"].fill = fill_sub
    ws["A2"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[2].height = 20

    headers = [
        "#", "Category", "Material Name", "Unit", "Per Bag (Kg)",
        f"Opening ({start_lbl})", "Total Inward", "Total Usage", f"Closing ({end_lbl})",
        "Inward (Kg)", "Usage (Kg)", "Closing (Kg)", "Inward Value (Rs)"
    ]
    ws.row_dimensions[3].height = 26
    for col_idx, h in enumerate(headers, 1):
        c = ws.cell(3, col_idx, h)
        c.font = font_hdr
        c.fill = fill_hdr
        c.border = border_cell
        c.alignment = Alignment(
            horizontal="center" if col_idx in (1, 4) else ("left" if col_idx in (2, 3) else "right"),
            vertical="center",
            wrap_text=True,
        )

    curr_row = 4
    sno = 1
    group_subtot_rows = []
    flat_materials = []

    for grp_name, items in grouped.items():
        ws.merge_cells(start_row=curr_row, start_column=1, end_row=curr_row, end_column=13)
        gc = ws.cell(curr_row, 1, f"{grp_name.upper()} ({len(items)} items)")
        gc.font = font_grp
        gc.alignment = Alignment(horizontal="left", vertical="center", indent=1)
        for ci in range(1, 14):
            ws.cell(curr_row, ci).fill = fill_grp
            ws.cell(curr_row, ci).border = border_cell
        ws.row_dimensions[curr_row].height = 21
        curr_row += 1

        start_item_row = curr_row
        for idx, it in enumerate(items):
            flat_materials.append(it)
            row_fill = fill_white if idx % 2 == 0 else fill_zebra
            ws.row_dimensions[curr_row].height = 19

            ws.cell(curr_row, 1, sno).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(curr_row, 2, grp_name).alignment = Alignment(horizontal="left", vertical="center")
            ws.cell(curr_row, 3, it["name"]).alignment = Alignment(horizontal="left", vertical="center")
            ws.cell(curr_row, 4, it["unit"]).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(curr_row, 5, it["per_bag"] if it["per_bag"] > 0 else None).number_format = "#,##0.00"
            ws.cell(curr_row, 6, it["opening"]).number_format = "#,##0.00"
            ws.cell(curr_row, 7, it["inward"]).number_format = "#,##0.00"
            ws.cell(curr_row, 8, it["used"]).number_format = "#,##0.00"
            ws.cell(curr_row, 9, f"=F{curr_row}+G{curr_row}-H{curr_row}").number_format = "#,##0.00"
            ws.cell(curr_row, 10, f'=IF(E{curr_row}>0,G{curr_row}*E{curr_row},IF(LOWER(D{curr_row})="kg",G{curr_row},""))').number_format = "#,##0.00"
            ws.cell(curr_row, 11, f'=IF(E{curr_row}>0,H{curr_row}*E{curr_row},IF(LOWER(D{curr_row})="kg",H{curr_row},""))').number_format = "#,##0.00"
            ws.cell(curr_row, 12, f'=IF(E{curr_row}>0,I{curr_row}*E{curr_row},IF(LOWER(D{curr_row})="kg",I{curr_row},""))').number_format = "#,##0.00"
            ws.cell(curr_row, 13, it["total_cost"] if it["total_cost"] > 0 else 0).number_format = "#,##0.00"

            for ci in range(1, 14):
                cell = ws.cell(curr_row, ci)
                cell.font = font_data
                cell.fill = row_fill
                cell.border = border_cell
                if ci >= 5:
                    cell.alignment = Alignment(horizontal="right", vertical="center")

            if it["inward"] > 0:
                ws.cell(curr_row, 7).font = font_inw
                ws.cell(curr_row, 7).fill = fill_inw_bg
            if it["used"] > 0:
                ws.cell(curr_row, 8).font = font_used
                ws.cell(curr_row, 8).fill = fill_used_bg
            if it["closing"] < 0:
                ws.cell(curr_row, 9).font = font_neg
                ws.cell(curr_row, 9).fill = fill_neg
            else:
                ws.cell(curr_row, 9).font = font_bold
                ws.cell(curr_row, 9).fill = fill_close_bg

            sno += 1
            curr_row += 1

        end_item_row = curr_row - 1
        ws.row_dimensions[curr_row].height = 20
        ws.merge_cells(start_row=curr_row, start_column=1, end_row=curr_row, end_column=5)
        ws.cell(curr_row, 1, f"{grp_name} Subtotal").alignment = Alignment(horizontal="right", vertical="center")
        for ci in range(6, 14):
            col_l = get_column_letter(ci)
            ws.cell(curr_row, ci, f"=SUM({col_l}{start_item_row}:{col_l}{end_item_row})").number_format = "#,##0.00"
            ws.cell(curr_row, ci).alignment = Alignment(horizontal="right", vertical="center")
        for ci in range(1, 14):
            ws.cell(curr_row, ci).font = font_subtot
            ws.cell(curr_row, ci).fill = fill_subtot
            ws.cell(curr_row, ci).border = border_total

        group_subtot_rows.append((grp_name, curr_row, len(items)))
        curr_row += 1

    ws.row_dimensions[curr_row].height = 24
    ws.merge_cells(start_row=curr_row, start_column=1, end_row=curr_row, end_column=5)
    ws.cell(curr_row, 1, f"GRAND TOTAL (ALL {total_mats} MATERIALS)").alignment = Alignment(horizontal="right", vertical="center")
    if group_subtot_rows:
        for ci in range(6, 14):
            col_l = get_column_letter(ci)
            refs = ",".join(f"{col_l}{r}" for _, r, _ in group_subtot_rows)
            ws.cell(curr_row, ci, f"=SUM({refs})").number_format = "#,##0.00"
            ws.cell(curr_row, ci).alignment = Alignment(horizontal="right", vertical="center")
    for ci in range(1, 14):
        ws.cell(curr_row, ci).font = font_tot
        ws.cell(curr_row, ci).fill = fill_navy
        ws.cell(curr_row, ci).border = border_total

    ws.freeze_panes = "D4"
    widths_s1 = [5, 18, 34, 8, 12, 16, 17, 17, 17, 14, 14, 14, 17]
    for idx, w in enumerate(widths_s1, 1):
        ws.column_dimensions[get_column_letter(idx)].width = w
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0

    # ── SHEET 2: Group Summary ─────────────────────────────────────────────────
    ws2 = wb.create_sheet("Group Summary")
    ws2.merge_cells("A1:J1")
    ws2["A1"] = f"RAW MATERIAL — GROUP-WISE MONTHLY SUMMARY ({period_label})"
    ws2["A1"].font = font_title
    ws2["A1"].fill = fill_navy
    ws2["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws2.row_dimensions[1].height = 28

    g_headers = [
        "#", "Category / Group", "Items",
        f"Opening ({start_lbl})", "Total Inward", "Total Usage", f"Closing ({end_lbl})",
        "Inward (Kg)", "Usage (Kg)", "Closing (Kg)"
    ]
    ws2.row_dimensions[2].height = 24
    for ci, h in enumerate(g_headers, 1):
        c = ws2.cell(2, ci, h)
        c.font = font_hdr
        c.fill = fill_hdr
        c.border = border_cell
        c.alignment = Alignment(horizontal="center" if ci in (1, 3) else ("left" if ci == 2 else "right"), vertical="center")

    r2 = 3
    for idx, (gname, srow, cnt) in enumerate(group_subtot_rows, 1):
        ws2.row_dimensions[r2].height = 20
        rf = fill_white if idx % 2 == 1 else fill_zebra
        ws2.cell(r2, 1, idx).alignment = Alignment(horizontal="center", vertical="center")
        ws2.cell(r2, 2, gname).alignment = Alignment(horizontal="left", vertical="center")
        ws2.cell(r2, 3, cnt).alignment = Alignment(horizontal="center", vertical="center")
        for ci, src_col in [(4, "F"), (5, "G"), (6, "H"), (7, "I"), (8, "J"), (9, "K"), (10, "L")]:
            c = ws2.cell(r2, ci, f"='{summary_sheet_name}'!{src_col}{srow}")
            c.number_format = "#,##0.00"
            c.alignment = Alignment(horizontal="right", vertical="center")
        for ci in range(1, 11):
            ws2.cell(r2, ci).font = font_bold if ci in (2, 7) else font_data
            ws2.cell(r2, ci).fill = rf
            ws2.cell(r2, ci).border = border_cell
        r2 += 1

    ws2.row_dimensions[r2].height = 24
    ws2.merge_cells(start_row=r2, start_column=1, end_row=r2, end_column=2)
    ws2.cell(r2, 1, "GRAND TOTAL").alignment = Alignment(horizontal="right", vertical="center")
    if r2 > 3:
        ws2.cell(r2, 3, f"=SUM(C3:C{r2-1})").alignment = Alignment(horizontal="center", vertical="center")
        for ci in range(4, 11):
            cl = get_column_letter(ci)
            c = ws2.cell(r2, ci, f"=SUM({cl}3:{cl}{r2-1})")
            c.number_format = "#,##0.00"
            c.alignment = Alignment(horizontal="right", vertical="center")
    for ci in range(1, 11):
        ws2.cell(r2, ci).font = font_tot
        ws2.cell(r2, ci).fill = fill_navy
        ws2.cell(r2, ci).border = border_total
    for idx, w in enumerate([5, 24, 8, 17, 18, 18, 17, 15, 15, 15], 1):
        ws2.column_dimensions[get_column_letter(idx)].width = w

    # ── SHEET 3: Movement Only ─────────────────────────────────────────────────
    ws3 = wb.create_sheet("Movement Only")
    ws3.merge_cells("A1:L1")
    ws3["A1"] = f"{period_label} — ITEMS WITH INWARD OR USAGE ACTIVITY"
    ws3["A1"].font = font_title
    ws3["A1"].fill = fill_navy
    ws3["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws3.row_dimensions[1].height = 28

    a_headers = headers[:12]
    ws3.row_dimensions[2].height = 24
    for ci, h in enumerate(a_headers, 1):
        c = ws3.cell(2, ci, h)
        c.font = font_hdr
        c.fill = fill_hdr
        c.border = border_cell
        c.alignment = Alignment(horizontal="center" if ci in (1, 4) else ("left" if ci in (2, 3) else "right"), vertical="center")

    active_mats = [m for m in flat_materials if m["inward"] > 0 or m["used"] > 0]
    r3 = 3
    for idx, it in enumerate(active_mats, 1):
        ws3.row_dimensions[r3].height = 19
        rf = fill_white if idx % 2 == 1 else fill_zebra
        ws3.cell(r3, 1, idx).alignment = Alignment(horizontal="center", vertical="center")
        ws3.cell(r3, 2, it["group"]).alignment = Alignment(horizontal="left", vertical="center")
        ws3.cell(r3, 3, it["name"]).alignment = Alignment(horizontal="left", vertical="center")
        ws3.cell(r3, 4, it["unit"]).alignment = Alignment(horizontal="center", vertical="center")
        ws3.cell(r3, 5, it["per_bag"] if it["per_bag"] > 0 else None).number_format = "#,##0.00"
        ws3.cell(r3, 6, it["opening"]).number_format = "#,##0.00"
        ws3.cell(r3, 7, it["inward"]).number_format = "#,##0.00"
        ws3.cell(r3, 8, it["used"]).number_format = "#,##0.00"
        ws3.cell(r3, 9, f"=F{r3}+G{r3}-H{r3}").number_format = "#,##0.00"
        ws3.cell(r3, 10, f'=IF(E{r3}>0,G{r3}*E{r3},IF(LOWER(D{r3})="kg",G{r3},""))').number_format = "#,##0.00"
        ws3.cell(r3, 11, f'=IF(E{r3}>0,H{r3}*E{r3},IF(LOWER(D{r3})="kg",H{r3},""))').number_format = "#,##0.00"
        ws3.cell(r3, 12, f'=IF(E{r3}>0,I{r3}*E{r3},IF(LOWER(D{r3})="kg",I{r3},""))').number_format = "#,##0.00"
        for ci in range(1, 13):
            c = ws3.cell(r3, ci)
            c.font = font_data
            c.fill = rf
            c.border = border_cell
            if ci >= 5:
                c.alignment = Alignment(horizontal="right", vertical="center")
        if it["inward"] > 0:
            ws3.cell(r3, 7).font = font_inw
            ws3.cell(r3, 7).fill = fill_inw_bg
        if it["used"] > 0:
            ws3.cell(r3, 8).font = font_used
            ws3.cell(r3, 8).fill = fill_used_bg
        if it["closing"] < 0:
            ws3.cell(r3, 9).font = font_neg
            ws3.cell(r3, 9).fill = fill_neg
        else:
            ws3.cell(r3, 9).font = font_bold
            ws3.cell(r3, 9).fill = fill_close_bg
        r3 += 1

    ws3.row_dimensions[r3].height = 24
    ws3.merge_cells(start_row=r3, start_column=1, end_row=r3, end_column=5)
    ws3.cell(r3, 1, f"TOTAL ({len(active_mats)} ACTIVE ITEMS)").alignment = Alignment(horizontal="right", vertical="center")
    if r3 > 3:
        for ci in range(6, 13):
            cl = get_column_letter(ci)
            c = ws3.cell(r3, ci, f"=SUM({cl}3:{cl}{r3-1})")
            c.number_format = "#,##0.00"
            c.alignment = Alignment(horizontal="right", vertical="center")
    for ci in range(1, 13):
        ws3.cell(r3, ci).font = font_tot
        ws3.cell(r3, ci).fill = fill_navy
        ws3.cell(r3, ci).border = border_total
    ws3.freeze_panes = "D3"
    for idx, w in enumerate(widths_s1[:12], 1):
        ws3.column_dimensions[get_column_letter(idx)].width = w

    # ── SHEET 4: Inward Register ───────────────────────────────────────────────
    ws4 = wb.create_sheet("Inward Register")
    ws4.merge_cells("A1:L1")
    ws4["A1"] = f"{period_label} — RAW MATERIAL INWARD / PURCHASE REGISTER"
    ws4["A1"].font = font_title
    ws4["A1"].fill = fill_navy
    ws4["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws4.row_dimensions[1].height = 28

    i_headers = [
        "#", "Date", "Category", "Material Name", "Qty Received", "Unit",
        "Rate (Rs/Unit)", "Total Cost (Rs)", "Supplier", "Bill / Challan No", "Vehicle No", "Notes"
    ]
    ws4.row_dimensions[2].height = 24
    for ci, h in enumerate(i_headers, 1):
        c = ws4.cell(2, ci, h)
        c.font = font_hdr
        c.fill = fill_hdr
        c.border = border_cell
        c.alignment = Alignment(horizontal="center" if ci in (1, 2, 6) else ("right" if ci in (5, 7, 8) else "left"), vertical="center")

    r4 = 3
    for idx, tx in enumerate(inward_txns, 1):
        ws4.row_dimensions[r4].height = 19
        rf = fill_white if idx % 2 == 1 else fill_zebra
        ws4.cell(r4, 1, idx).alignment = Alignment(horizontal="center", vertical="center")
        ws4.cell(r4, 2, tx["date"]).alignment = Alignment(horizontal="center", vertical="center")
        ws4.cell(r4, 3, tx["group"]).alignment = Alignment(horizontal="left", vertical="center")
        ws4.cell(r4, 4, tx["material"]).alignment = Alignment(horizontal="left", vertical="center")
        ws4.cell(r4, 5, tx["received_quantity"]).number_format = "#,##0.00"
        ws4.cell(r4, 5).alignment = Alignment(horizontal="right", vertical="center")
        ws4.cell(r4, 6, tx["unit"]).alignment = Alignment(horizontal="center", vertical="center")
        ws4.cell(r4, 7, tx["rate_per_unit"] if tx["rate_per_unit"] > 0 else None).number_format = "#,##0.00"
        ws4.cell(r4, 7).alignment = Alignment(horizontal="right", vertical="center")
        ws4.cell(r4, 8, tx["total_cost"] if tx["total_cost"] > 0 else 0).number_format = "#,##0.00"
        ws4.cell(r4, 8).alignment = Alignment(horizontal="right", vertical="center")
        ws4.cell(r4, 9, tx["supplier_name"] or "-").alignment = Alignment(horizontal="left", vertical="center")
        ws4.cell(r4, 10, tx["bill_challan_no"] or "-").alignment = Alignment(horizontal="left", vertical="center")
        ws4.cell(r4, 11, tx["vehicle_no"] or "-").alignment = Alignment(horizontal="left", vertical="center")
        ws4.cell(r4, 12, tx["notes"] or "-").alignment = Alignment(horizontal="left", vertical="center")
        for ci in range(1, 13):
            ws4.cell(r4, ci).font = font_inw if ci == 5 else font_data
            ws4.cell(r4, ci).fill = rf
            ws4.cell(r4, ci).border = border_cell
        r4 += 1

    ws4.row_dimensions[r4].height = 24
    ws4.merge_cells(start_row=r4, start_column=1, end_row=r4, end_column=4)
    ws4.cell(r4, 1, f"TOTAL ({len(inward_txns)} ENTRIES)").alignment = Alignment(horizontal="right", vertical="center")
    if r4 > 3:
        ws4.cell(r4, 5, f"=SUM(E3:E{r4-1})").number_format = "#,##0.00"
        ws4.cell(r4, 5).alignment = Alignment(horizontal="right", vertical="center")
        ws4.cell(r4, 8, f"=SUM(H3:H{r4-1})").number_format = "#,##0.00"
        ws4.cell(r4, 8).alignment = Alignment(horizontal="right", vertical="center")
    for ci in range(1, 13):
        ws4.cell(r4, ci).font = font_tot
        ws4.cell(r4, ci).fill = fill_navy
        ws4.cell(r4, ci).border = border_total
    for idx, w in enumerate([5, 12, 18, 32, 14, 8, 14, 16, 24, 18, 14, 28], 1):
        ws4.column_dimensions[get_column_letter(idx)].width = w

    response = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = f'attachment; filename="Raw_Material_Report_{file_slug}.xlsx"'
    wb.save(response)
    return response

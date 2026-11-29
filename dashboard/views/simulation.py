"""IoT simulation pages: live feed, manual tick and one-shot simulation run."""

import random
from datetime import timedelta

from django.contrib import messages
from django.db.models import F
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from assets.models import Asset
from inventory.models import Inventory
from simulation.engine import run_cycle
from simulation.models import (
    InventoryTransaction,
    MqttPipelineStatus,
    SensorReading,
    SimulationEvent,
)

from dashboard.permissions import INVENTORY_READ_ROLES, can_access, in_role

# A broker with no message in this long is considered idle/disconnected for
# display purposes, even though the DB connection itself is unaffected.
MQTT_IDLE_THRESHOLD = timedelta(seconds=20)


@can_access('ADMIN', 'TECHNICIAN')
def simulation_page(request):
    readings = SensorReading.objects.select_related('asset')[:40]
    events = SimulationEvent.objects.select_related('asset')[:40]

    pipeline = MqttPipelineStatus.current()
    mqtt_connected = bool(
        pipeline and pipeline.last_message_at
        and timezone.now() - pipeline.last_message_at < MQTT_IDLE_THRESHOLD
    )

    return render(request, 'dashboard/simulation.html', {
        'readings': readings,
        'events': events,
        'assets': Asset.objects.all(),
        'mqtt_connected': mqtt_connected,
        'mqtt_message_count': pipeline.message_count if pipeline else 0,
        'mqtt_last_message_at': pipeline.last_message_at if pipeline else None,
    })


@can_access('ADMIN', 'TECHNICIAN')
def simulation_feed(request):
    """Live operations feed. The UI polls this endpoint without page refresh."""
    since = request.GET.get('since')
    qs = SimulationEvent.objects.select_related('asset').all()
    if since:
        try:
            qs = qs.filter(id__gt=int(since))
        except (ValueError, TypeError):
            pass

    events = list(qs[:30])[::-1]
    latest = SimulationEvent.objects.first()
    latest_reading = SensorReading.objects.select_related('asset').first()
    can_view_inventory = in_role(request.user, INVENTORY_READ_ROLES)

    inventory_flow = {
        'transactions': 0,
        'inbound_transactions': 0,
        'outbound_transactions': 0,
        'inbound_units': 0,
        'outbound_units': 0,
        'low_stock': 0,
    }
    recent_transactions = []

    # Technicians can view sensor activity, but inventory movements are role-restricted.
    if can_view_inventory:
        minute_ago = timezone.now() - timedelta(minutes=1)
        tx_qs = InventoryTransaction.objects.select_related('item').filter(
            created_at__gte=minute_ago
        )
        inbound = tx_qs.filter(movement=InventoryTransaction.Movement.INBOUND)
        outbound = tx_qs.filter(movement=InventoryTransaction.Movement.OUTBOUND)
        inventory_flow = {
            'transactions': tx_qs.count(),
            'inbound_transactions': inbound.count(),
            'outbound_transactions': outbound.count(),
            'inbound_units': sum(item.quantity for item in inbound),
            'outbound_units': sum(item.quantity for item in outbound),
            'low_stock': Inventory.objects.filter(
                quantity_on_hand__lte=F('reorder_level')
            ).count(),
        }
        recent_transactions = [{
            'id': item.id,
            'time': timezone.localtime(item.created_at).strftime('%H:%M:%S'),
            'movement': item.movement,
            'quantity': item.quantity,
            'item': item.item.item_name,
            'sku': item.item.sku,
            'reference': item.reference,
            'actor': item.actor_name,
        } for item in tx_qs[:20]]

    return JsonResponse({
        'server_time': timezone.now().isoformat(),
        'latest_event_id': latest.id if latest else 0,
        'engine_alive': bool(latest and latest.created_at >= timezone.now() - timedelta(seconds=8)),
        'events': [{
            'id': e.id,
            'time': timezone.localtime(e.created_at).strftime('%H:%M:%S'),
            'type': e.event_type.replace('_', ' ').title(),
            'message': e.message,
            'severity': e.severity,
            'asset': e.asset.name if e.asset else '',
            'actor': e.actor_name,
        } for e in events],
        'latest_reading': ({
            'asset': latest_reading.asset.name,
            'temperature': latest_reading.temperature,
            'vibration': latest_reading.vibration,
            'anomaly': latest_reading.is_anomaly,
            'ai_anomaly': latest_reading.ai_is_anomaly,
            'time': timezone.localtime(latest_reading.timestamp).strftime('%H:%M:%S'),
        } if latest_reading else None),
        'inventory_flow': inventory_flow,
        'recent_transactions': recent_transactions,
    })


@can_access('ADMIN', 'TECHNICIAN')
def simulation_tick(request):
    """Run one simulation cycle (POST only) and return its result as JSON."""
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)
    result = run_cycle()
    return JsonResponse(result)


@can_access('ADMIN', 'TECHNICIAN')
@require_POST
def run_simulation(request):
    """Generate one reading per asset; anomalies move active assets to maintenance."""
    assets = list(Asset.objects.filter(status__in=[Asset.Status.ACTIVE, Asset.Status.MAINTENANCE]))
    now = timezone.now()
    for asset in assets:
        temp = round(random.uniform(20, 82), 1)
        vibration = round(random.uniform(0.4, 11), 2)
        anomaly = temp > 70 or vibration > 8
        SensorReading.objects.create(
            asset=asset,
            temperature=temp,
            vibration=vibration,
            is_anomaly=anomaly,
        )
        if anomaly and asset.status == Asset.Status.ACTIVE:
            asset.status = Asset.Status.MAINTENANCE
            asset.last_seen = now
            asset.save(update_fields=['status', 'last_seen'])
    messages.success(request, f'IoT simulation completed for {len(assets)} assets.')
    return redirect('simulation')

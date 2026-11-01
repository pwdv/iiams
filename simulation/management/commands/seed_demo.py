"""Seed the database with realistic IIAMS demo data."""

from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils.crypto import get_random_string
from django.utils import timezone

from assets.models import Asset, Category, Location
from inventory.models import Inventory
from maintenance.models import MaintenanceRequest
from procurement.matching import approve_invoice, receive_goods, record_invoice
from procurement.models import Invoice, PurchaseOrder, PurchaseOrderLine, Supplier
from users.models import Department

User = get_user_model()


class Command(BaseCommand):
    """Create realistic demo data for IIAMS."""

    help = 'Create realistic demo data for IIAMS.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--reset-stock',
            action='store_true',
            help='Reset every SKU to the demo baseline quantity after seeding.',
        )

    def handle(self, *args, **kwargs):
        depts = {}
        for name, loc in [
            ('IT Operations', 'Riyadh HQ'),
            ('Inventory Operations', 'Riyadh DC'),
            ('Procurement', 'Riyadh HQ'),
            ('Maintenance', 'Riyadh HQ'),
            ('Internal Audit', 'Riyadh HQ'),
        ]:
            depts[name] = Department.objects.get_or_create(
                dept_name=name, defaults={'location': loc}
            )[0]
        users = [
            ('admin', 'System', 'Admin', 'ADMIN', True, 'IT Operations'),
            ('manager', 'Sara', 'Alqahtani', 'MANAGER', False, 'IT Operations'),
            ('warehouse', 'Faisal', 'Alharbi', 'WAREHOUSE', False, 'Inventory Operations'),
            ('procurement', 'Noura', 'Alotaibi', 'PROCUREMENT', False, 'Procurement'),
            ('technician', 'Yousef', 'Alzahrani', 'TECHNICIAN', False, 'Maintenance'),
            ('auditor', 'Reem', 'Alshehri', 'AUDITOR', False, 'Internal Audit'),
        ]
        created = {}
        initial_passwords = []
        for username, first, last, role, superuser, dept in users:
            u, was_created = User.objects.get_or_create(
                username=username,
                defaults={
                    'first_name': first,
                    'last_name': last,
                    'email': f'{username}@iiams.local',
                    'role': role,
                    'department': depts[dept],
                    'is_staff': superuser,
                    'is_superuser': superuser,
                    'is_active': True,
                },
            )
            if was_created:
                password = get_random_string(24)
                u.set_password(password)
                u.save()
                initial_passwords.append((username, password))
            created[username] = u
        system_user, _ = User.objects.get_or_create(
            username='system',
            defaults={
                'first_name': 'System',
                'last_name': 'Automation',
                'role': User.Role.ADMIN,
                'is_active': False,
                'is_staff': False,
                'is_superuser': False,
            },
        )
        system_user.is_active = False
        system_user.set_unusable_password()
        system_user.save()
        cats = {}
        for n in ['Laptops', 'Networking', 'Servers', 'Mobile Devices', 'Office Equipment']:
            cats[n] = Category.objects.get_or_create(name=n)[0]
        locs = {}
        for b, f, r in [
            ('HQ Building', '2', 'IT-201'),
            ('HQ Building', '3', 'Server-01'),
            ('Distribution Center', '1', 'WH-04'),
            ('HQ Building', '1', 'Proc-08'),
        ]:
            locs[r] = Location.objects.get_or_create(building=b, floor=f, room=r)[0]
        assets = [
            (
                'Dell Latitude 7450', 'DL-7450-001', 'Laptops', 'IT-201',
                created['manager'], 8200, 6900, Asset.Status.ACTIVE,
            ),
            (
                'Cisco Catalyst 9300', 'C9K-9300-014', 'Networking', 'Server-01',
                None, 14500, 11200, Asset.Status.ACTIVE,
            ),
            (
                'HPE ProLiant DL380', 'HP-DL380-022', 'Servers', 'Server-01',
                created['technician'], 32500, 24800, Asset.Status.MAINTENANCE,
            ),
            (
                'iPhone 16 Pro', 'APL-IP16-008', 'Mobile Devices', 'Proc-08',
                created['procurement'], 5200, 4700, Asset.Status.ACTIVE,
            ),
            (
                'Zebra TC58 Scanner', 'ZBR-TC58-031', 'Mobile Devices', 'WH-04',
                created['warehouse'], 3100, 2700, Asset.Status.ACTIVE,
            ),
            (
                'Lenovo ThinkPad T14', 'LN-T14-117', 'Laptops', 'IT-201',
                created['manager'], 6100, 4800, Asset.Status.ACTIVE,
            ),
        ]
        for name, serial, cat, room, user, cost, val, status in assets:
            Asset.objects.update_or_create(
                serial_number=serial,
                defaults={
                    'name': name,
                    'category': cats[cat],
                    'location': locs[room],
                    'assigned_user': user,
                    'purchase_date': date.today() - timedelta(days=420),
                    'purchase_cost': cost,
                    'current_value': val,
                    'status': status,
                },
            )
        suppliers = []
        for name, score in [
            ('Gulf Tech Supplies', 94),
            ('Riyadh Network Solutions', 91),
            ('Al Noor Office Systems', 87),
            ('Enterprise Devices Co.', 96),
        ]:
            suppliers.append(
                Supplier.objects.get_or_create(
                    name=name,
                    defaults={
                        'performance_score': score,
                        'contact_person': 'Account Manager',
                        'email': name.lower().replace(' ', '') + '@example.local',
                    },
                )[0]
            )
        inv = [
            ('Cat6 Ethernet Cable 305m', 'CAB-CAT6-305', 'Networking', suppliers[1], 180, 35, 120),
            ('8GB DDR5 SODIMM', 'RAM-DDR5-8', 'Servers', suppliers[0], 240, 60, 180),
            ('16GB DDR5 SODIMM', 'RAM-DDR5-16', 'Servers', suppliers[0], 165, 45, 120),
            ('32GB DDR5 ECC DIMM', 'RAM-DDR5-ECC32', 'Servers', suppliers[0], 96, 25, 60),
            ('Laptop Dock USB-C', 'DOC-USBC-01', 'Laptops', suppliers[2], 84, 20, 60),
            ('Zebra Scanner Battery', 'ZBR-BAT-58', 'Mobile Devices', suppliers[3], 125, 30, 80),
            ('SSD 1TB NVMe', 'SSD-NVME-1T', 'Servers', suppliers[0], 72, 18, 50),
            ('SSD 2TB NVMe', 'SSD-NVME-2T', 'Servers', suppliers[0], 44, 12, 35),
            ('HDMI Cable 2m', 'CAB-HDMI-2M', 'Office Equipment', suppliers[2], 260, 50, 160),
            ('DisplayPort Cable 2m', 'CAB-DP-2M', 'Office Equipment', suppliers[2], 190, 40, 120),
            ('USB-C Cable 1m', 'CAB-USBC-1M', 'Office Equipment', suppliers[2], 320, 70, 200),
            (
                'USB-A to USB-C Adapter', 'ADP-USBA-USBC', 'Office Equipment',
                suppliers[2], 145, 35, 90,
            ),
            ('Wireless Keyboard', 'KB-WL-01', 'Office Equipment', suppliers[2], 110, 25, 70),
            ('Wireless Mouse', 'MS-WL-01', 'Office Equipment', suppliers[2], 175, 35, 100),
            ('Laptop Charger 65W', 'CHG-LAP-65W', 'Laptops', suppliers[3], 92, 20, 60),
            ('Laptop Charger 90W', 'CHG-LAP-90W', 'Laptops', suppliers[3], 64, 16, 45),
            ('Laptop Sleeve 15-inch', 'SLV-LAP-15', 'Laptops', suppliers[2], 135, 30, 80),
            ('RJ45 Connector Pack', 'NET-RJ45-100', 'Networking', suppliers[1], 420, 80, 250),
            ('Keystone Jack Cat6', 'NET-KJ-C6', 'Networking', suppliers[1], 210, 45, 140),
            ('SFP 1G Multimode', 'SFP-1G-MM', 'Networking', suppliers[1], 58, 12, 35),
            ('SFP 10G SR', 'SFP-10G-SR', 'Networking', suppliers[1], 37, 10, 25),
            ('Cisco Console Cable', 'NET-CNSL-01', 'Networking', suppliers[1], 76, 18, 50),
            ('Rack Power Strip', 'RACK-PDU-8', 'Networking', suppliers[1], 32, 8, 20),
            ('Patch Panel 24 Port', 'NET-PP-24', 'Networking', suppliers[1], 28, 7, 18),
            ('UPS Battery 12V', 'UPS-BAT-12V', 'Servers', suppliers[0], 51, 12, 30),
            ('Server Fan Module', 'SRV-FAN-DL380', 'Servers', suppliers[0], 23, 6, 15),
            ('Server Rail Kit', 'SRV-RAIL-DL380', 'Servers', suppliers[0], 5, 5, 12),
            ('Thermal Paste 5g', 'THERMAL-5G', 'Servers', suppliers[0], 88, 20, 50),
            ('iPhone USB-C Adapter', 'MOB-IPH-ADP', 'Mobile Devices', suppliers[3], 105, 25, 70),
            (
                'iPhone Protective Case', 'MOB-IPH-CASE', 'Mobile Devices',
                suppliers[3], 210, 50, 140,
            ),
            ('Screen Protector Pack', 'MOB-SP-10', 'Mobile Devices', suppliers[3], 170, 40, 100),
            ('Zebra TC58 Hand Strap', 'ZBR-STRAP-58', 'Mobile Devices', suppliers[3], 115, 25, 70),
            ('Printer Toner Black', 'PRT-TON-BLK', 'Office Equipment', suppliers[2], 47, 12, 30),
            ('Printer Toner Cyan', 'PRT-TON-CYN', 'Office Equipment', suppliers[2], 31, 8, 20),
            ('A4 Paper Box', 'PPR-A4-BOX', 'Office Equipment', suppliers[2], 155, 30, 100),
            ('Label Roll 100x50', 'LBL-100X50', 'Office Equipment', suppliers[2], 98, 20, 65),
            ('Barcode Label Roll', 'LBL-BARCODE', 'Office Equipment', suppliers[3], 130, 30, 85),
            ('Ethernet Tester', 'NET-TESTER-01', 'Networking', suppliers[1], 14, 4, 10),
            ('Cable Management Pack', 'CAB-MGMT-50', 'Networking', suppliers[1], 76, 18, 50),
            ('ESD Wrist Strap', 'ESD-WRIST-01', 'Servers', suppliers[0], 14, 15, 40),
        ]
        for name, sku, cat, sup, qty, level, rqty in inv:
            item, item_created = Inventory.objects.update_or_create(
                sku=sku,
                defaults={
                    'item_name': name,
                    'category': cats[cat],
                    'supplier': sup,
                    'reorder_level': level,
                    'reorder_qty': rqty,
                },
            )
            if item_created:
                item.quantity_on_hand = qty
                item.save(update_fields=['quantity_on_hand'])
        for i, sup in enumerate(suppliers[:3], 1):
            po_status = [
                PurchaseOrder.Status.SENT,
                PurchaseOrder.Status.PARTIALLY_DELIVERED,
                PurchaseOrder.Status.DRAFT,
            ][i - 1]
            # The live simulation also creates POs with these same
            # supplier/requester/status values, so get_or_create() would raise
            # MultipleObjectsReturned after the engine has run for a while.
            # Only seed one if none matching exists yet.
            if not PurchaseOrder.objects.filter(
                supplier=sup, requested_by=created['procurement'], status=po_status
            ).exists():
                PurchaseOrder.objects.create(
                    supplier=sup,
                    requested_by=created['procurement'],
                    status=po_status,
                    expected_delivery=date.today() + timedelta(days=5 + i * 3),
                    total_value=[18500, 9200, 4300][i - 1],
                )
        self.seed_matching_demo(suppliers, created)
        hp = Asset.objects.get(serial_number='HP-DL380-022')
        MaintenanceRequest.objects.get_or_create(
            asset=hp,
            status=MaintenanceRequest.Status.OPEN,
            defaults={
                'title': 'High Vibration - Inspect Cooling Subsystem',
                'technician': created['technician'],
                'requested_by': created['manager'],
                'scheduled_date': timezone.now() + timedelta(days=2),
                'description': (
                    'High vibration reading detected during routine monitoring. '
                    'Inspect cooling and storage subsystem.'
                ),
                'cost': 1250,
            },
        )
        if kwargs.get('reset_stock'):
            for name, sku, cat, sup, qty, level, rqty in inv:
                Inventory.objects.filter(sku=sku).update(quantity_on_hand=qty)
        self.stdout.write(
            self.style.SUCCESS('Demo data is ready. Existing account passwords were preserved.')
        )
        if initial_passwords:
            self.stdout.write('Initial passwords for newly created demo accounts (save these now):')
            for username, password in initial_passwords:
                self.stdout.write(f'  {username}: {password}')

    def seed_matching_demo(self, suppliers, created):
        """Give the three-way matching screens a few realistic scenarios.

        The PO lines, deliveries and invoices below give the screens something
        to show from the first run. Each scenario is guarded so re-running the
        seed never duplicates it.
        """
        proc, warehouse = created['procurement'], created['warehouse']
        item = lambda sku: Inventory.objects.get(sku=sku)

        def add_lines(po, rows):
            for sku, qty, price in rows:
                PurchaseOrderLine.objects.create(
                    po=po,
                    item=item(sku),
                    quantity_ordered=qty,
                    unit_price=price,
                )
            po.total_value = po.lines_total
            po.save(update_fields=['total_value'])

        def lineless_po(supplier, status):
            return (
                PurchaseOrder.objects.filter(
                    supplier=supplier,
                    status=status,
                    requested_by=proc,
                    lines__isnull=True,
                )
                .order_by('id')
                .first()
            )

        # 1) Sent order, nothing delivered yet: ready for "Receive goods".
        if not PurchaseOrderLine.objects.filter(
            po__supplier=suppliers[0], item__sku='SRV-FAN-DL380'
        ).exists():
            po = lineless_po(suppliers[0], PurchaseOrder.Status.SENT)
            if po:
                add_lines(
                    po,
                    [
                        ('SRV-FAN-DL380', 10, '185.00'),
                        ('THERMAL-5G', 40, '12.50'),
                    ],
                )

        # 2) Partly delivered, and the supplier billed for everything: a discrepancy.
        if not Invoice.objects.filter(invoice_number='INV-DEMO-2001').exists():
            po = lineless_po(suppliers[1], PurchaseOrder.Status.PARTIALLY_DELIVERED)
            if po:
                add_lines(
                    po,
                    [
                        ('CAB-MGMT-50', 50, '22.00'),
                        ('NET-TESTER-01', 10, '95.00'),
                    ],
                )
                lines = {l.item.sku: l for l in po.lines.select_related('item')}
                receive_goods(
                    po,
                    warehouse,
                    {
                        lines['CAB-MGMT-50'].pk: 30,
                        lines['NET-TESTER-01'].pk: 4,
                    },
                    delivery_note='DN-2001',
                )
                record_invoice(
                    po,
                    proc,
                    'INV-DEMO-2001',
                    date.today(),
                    {
                        lines['CAB-MGMT-50'].pk: (50, Decimal('22.00')),
                        lines['NET-TESTER-01'].pk: (10, Decimal('95.00')),
                    },
                )

        # 3) Draft order with one line: lines can still be edited.
        if not PurchaseOrderLine.objects.filter(
            po__supplier=suppliers[2], item__sku='PRT-TON-BLK'
        ).exists():
            po = lineless_po(suppliers[2], PurchaseOrder.Status.DRAFT)
            if po:
                add_lines(po, [('PRT-TON-BLK', 20, '310.00')])

        # 4) A complete, clean cycle: ordered, fully delivered, invoice matched and approved.
        if not Invoice.objects.filter(invoice_number='INV-DEMO-3001').exists():
            po = PurchaseOrder.objects.create(
                supplier=suppliers[3],
                requested_by=proc,
                status=PurchaseOrder.Status.SENT,
                expected_delivery=date.today() + timedelta(days=3),
            )
            add_lines(
                po,
                [
                    ('MOB-SP-10', 100, '4.50'),
                    ('MOB-IPH-CASE', 60, '15.00'),
                ],
            )
            lines = {l.item.sku: l for l in po.lines.select_related('item')}
            receive_goods(
                po,
                warehouse,
                {l.pk: l.quantity_ordered for l in lines.values()},
                delivery_note='DN-3001',
            )
            inv = record_invoice(
                po,
                proc,
                'INV-DEMO-3001',
                date.today(),
                {l.pk: (l.quantity_ordered, l.unit_price) for l in lines.values()},
            )
            # Recorded by procurement, approved by a manager.
            approve_invoice(inv, created['manager'])

"""Tests for the dashboard list pages and the operations console."""

from django.test import TestCase

from users.models import User


class ListPageLayoutTests(TestCase):
    """Maintenance and Procurement lists scroll in their own box with readable columns."""

    def setUp(self):
        User.objects.create_user('boss', password='pw', role='ADMIN')
        self.client.login(username='boss', password='pw')

    def test_growing_lists_scroll_inside_a_box(self):
        for url in ('/maintenance/', '/procurement/', '/inventory/', '/audit-log/'):
            page = self.client.get(url)
            self.assertContains(page, 'class="tablewrap tablewrap-list"', msg_prefix=url)

    def test_other_lists_are_not_put_in_a_scroll_box(self):
        for url in ('/assets/', '/suppliers/'):
            page = self.client.get(url)
            self.assertNotContains(page, 'class="tablewrap tablewrap-list"', msg_prefix=url)

    def test_column_headers_are_readable(self):
        maintenance = self.client.get('/maintenance/')
        for header in ('Maintenance Type', 'Scheduled Date'):
            self.assertContains(maintenance, f'>{header}</th>')
        self.assertNotContains(maintenance, 'maintenancetype')
        procurement = self.client.get('/procurement/')
        for header in ('Requested By', 'Expected Delivery', 'Total Value'):
            self.assertContains(procurement, f'>{header}</th>')
        self.assertContains(self.client.get('/inventory/'), '>SKU</th>')


class ReadOnlyRoleNavigationTests(TestCase):
    """The auditor reads everything, so the sidebar shows those pages with no create links."""

    def setUp(self):
        User.objects.create_user('auditor', password='pw', role='AUDITOR')
        User.objects.create_user('boss', password='pw', role='ADMIN')

    def test_auditor_sees_maintenance_and_procurement_in_the_sidebar(self):
        self.client.login(username='auditor', password='pw')
        page = self.client.get('/dashboard/')
        self.assertContains(page, 'href="/maintenance/"')
        self.assertContains(page, 'href="/procurement/"')

    def test_new_button_only_for_people_who_can_create(self):
        self.client.login(username='auditor', password='pw')
        for url in ('/maintenance/', '/procurement/'):
            self.assertNotContains(self.client.get(url), '>+ New</a>', msg_prefix=url)
        self.client.login(username='boss', password='pw')
        self.assertContains(self.client.get('/procurement/'), '>+ New</a>')


class OperationsConsoleTests(TestCase):
    """The operations console: the numbers it shows and the rows it lists."""

    def setUp(self):
        from assets.models import Category

        self.category = Category.objects.create(name='Networking')
        self.user = User.objects.create_user('boss', password='pw', role='ADMIN')
        self.client.login(username='boss', password='pw')

    def _item(self, sku, qty=20, level=10):
        from inventory.models import Inventory

        return Inventory.objects.create(
            item_name=f'Item {sku}', category=self.category, sku=sku,
            quantity_on_hand=qty, reorder_level=level,
        )

    def test_dashboard_kpis(self):
        from django.db.models import Sum
        from inventory.models import Inventory

        self._item('AAA-1', qty=30, level=10)
        self._item('BBB-2', qty=5, level=10)

        page = self.client.get('/dashboard/')
        self.assertEqual(page.status_code, 200)

        expected_units = Inventory.objects.aggregate(t=Sum('quantity_on_hand'))['t']
        self.assertEqual(page.context['inventory_units'], expected_units)
        self.assertEqual(page.context['low_count'], 1)
        self.assertEqual(
            page.context['low_count'],
            Inventory.objects.filter(quantity_on_hand__lte=10).count(),
        )

    def test_stock_health_by_category(self):
        # Four SKUs in one category, two of them sitting at their reorder level.
        for index in range(4):
            self._item(f'SK-{index}', qty=10 if index < 2 else 20, level=10)

        page = self.client.get('/dashboard/')
        category = page.context['categories'][0]
        self.assertEqual(category.name, 'Networking')
        self.assertEqual(category.total, 4)
        self.assertEqual(category.low, 2)
        self.assertEqual(category.healthy, 2)
        self.assertEqual(category.pct, 50)

    def test_attention_includes_low_stock_and_open_maintenance(self):
        from assets.models import Asset
        from maintenance.models import MaintenanceRequest

        self._item('LOW-1', qty=2, level=10)
        asset = Asset.objects.create(
            name='Switch 01', category=self.category, serial_number='SW-1',
        )
        MaintenanceRequest.objects.create(
            asset=asset, title='Replace fan', status=MaintenanceRequest.Status.OPEN,
        )

        page = self.client.get('/dashboard/')
        attention = page.context['attention']
        self.assertTrue(any(row['kind'] == 'Stock' for row in attention), attention)
        self.assertTrue(any(row['kind'] == 'Maintenance' for row in attention), attention)

    def test_invoice_discrepancy_only_for_allowed_roles(self):
        from procurement.models import Invoice, PurchaseOrder, Supplier

        supplier = Supplier.objects.create(name='Gulf Tech Supplies')
        po = PurchaseOrder.objects.create(supplier=supplier, total_value=100)
        Invoice.objects.create(
            po=po, invoice_number='INV-1', invoice_date='2026-01-01',
            status=Invoice.Status.DISCREPANCY,
        )

        User.objects.create_user('manager', password='pw', role='MANAGER')
        User.objects.create_user('tech', password='pw', role='TECHNICIAN')

        self.client.login(username='manager', password='pw')
        manager_attention = self.client.get('/dashboard/').context['attention']
        self.assertTrue(
            any(row['kind'] == 'Invoice' for row in manager_attention),
            manager_attention,
        )

        self.client.login(username='tech', password='pw')
        tech_attention = self.client.get('/dashboard/').context['attention']
        self.assertFalse(any(row['kind'] == 'Invoice' for row in tech_attention), tech_attention)

    def test_dashboard_table_is_limited_to_eight_rows(self):
        for index in range(15):
            self._item(f'ROW-{index:02d}', qty=5, level=1)

        page = self.client.get('/dashboard/')
        self.assertEqual(len(page.context['inventory_rows']), 8)

    def test_tabs_filter_counts(self):
        from inventory.models import Inventory

        self._item('IN-1', qty=50, level=10)
        self._item('LOW-1', qty=5, level=10)
        self._item('LOW-2', qty=2, level=10)

        page = self.client.get('/dashboard/')
        self.assertEqual(page.context['map_all_count'], 3)
        self.assertEqual(page.context['map_stock_count'], 1)
        self.assertEqual(page.context['map_low_count'], 2)

        self.assertEqual(
            Inventory.objects.filter(quantity_on_hand__gt=10).count(),
            page.context['map_stock_count'],
        )
        self.assertEqual(
            Inventory.objects.filter(quantity_on_hand__lte=10).count(),
            page.context['map_low_count'],
        )

        low_page = self.client.get('/dashboard/?status=LOW')
        self.assertEqual(len(low_page.context['inventory_rows']), 2)

    def test_bay_routes_are_gone(self):
        for url in ('/inventory/bays/', '/inventory/bays/1/'):
            self.assertEqual(self.client.get(url).status_code, 404, msg=url)

    def test_inventory_table_has_no_bay_column(self):
        page = self.client.get('/inventory/')
        self.assertNotContains(page, '>Bay</th>')
        self.assertNotContains(page, 'Storage bay')

"""Tests for three-way matching and the procurement pages."""

from datetime import date
from decimal import Decimal

from django.test import TestCase

from assets.models import Category
from inventory.models import Inventory
from simulation.models import InventoryTransaction
from users.models import AuditLog, Notification, User

from .matching import (
    MatchingError,
    approve_invoice,
    compare_invoice,
    match_invoice,
    receive_goods,
    record_invoice,
    reject_invoice,
)
from .models import Invoice, PurchaseOrder, PurchaseOrderLine, Supplier


class ThreeWayMatchingTests(TestCase):
    """PO: 10 x Widget @ 100.00 and 5 x Gadget @ 40.00."""

    def setUp(self):
        self.procurement = User.objects.create_user('proc', password='x', role='PROCUREMENT')
        self.warehouse = User.objects.create_user('wh', password='x', role='WAREHOUSE')
        self.manager = User.objects.create_user('boss', password='x', role='MANAGER')
        category = Category.objects.create(name='Parts')
        supplier = Supplier.objects.create(name='Acme')
        self.widget = Inventory.objects.create(
            item_name='Widget',
            category=category,
            sku='W-1',
            quantity_on_hand=3,
        )
        self.gadget = Inventory.objects.create(
            item_name='Gadget',
            category=category,
            sku='G-1',
            quantity_on_hand=0,
        )
        self.po = PurchaseOrder.objects.create(
            supplier=supplier,
            requested_by=self.procurement,
            status=PurchaseOrder.Status.SENT,
        )
        self.w_line = PurchaseOrderLine.objects.create(
            po=self.po,
            item=self.widget,
            quantity_ordered=10,
            unit_price=Decimal('100.00'),
        )
        self.g_line = PurchaseOrderLine.objects.create(
            po=self.po,
            item=self.gadget,
            quantity_ordered=5,
            unit_price=Decimal('40.00'),
        )

    # helpers
    def receive(self, widget=0, gadget=0):
        return receive_goods(
            self.po,
            self.warehouse,
            {self.w_line.pk: widget, self.g_line.pk: gadget},
            delivery_note='DN-1',
        )

    def invoice(self, number='INV-1', widget=(10, '100.00'), gadget=(5, '40.00')):
        lines = {
            self.w_line.pk: (widget[0], Decimal(widget[1])),
            self.g_line.pk: (gadget[0], Decimal(gadget[1])),
        }
        return record_invoice(self.po, self.procurement, number, date(2026, 10, 1), lines)

    # ---- receiving
    def test_partial_receipt_updates_stock_status_and_history(self):
        self.receive(widget=4)
        self.widget.refresh_from_db()
        self.po.refresh_from_db()
        self.assertEqual(self.widget.quantity_on_hand, 7)
        self.assertEqual(self.po.status, PurchaseOrder.Status.PARTIALLY_DELIVERED)
        tx = InventoryTransaction.objects.get(item=self.widget)
        self.assertEqual((tx.movement, tx.quantity), (InventoryTransaction.Movement.INBOUND, 4))
        self.assertIn(f'PO-{self.po.pk}', tx.reference)

    def test_full_receipt_marks_po_delivered(self):
        self.receive(widget=6)
        self.receive(widget=4, gadget=5)
        self.po.refresh_from_db()
        self.assertEqual(self.po.status, PurchaseOrder.Status.DELIVERED)

    def test_cannot_receive_more_than_outstanding(self):
        self.receive(widget=8)
        with self.assertRaises(MatchingError):
            self.receive(widget=3)
        self.widget.refresh_from_db()
        # 3 + 8; the failed receipt changed nothing.
        self.assertEqual(self.widget.quantity_on_hand, 11)

    def test_cannot_receive_on_draft_or_empty_entry(self):
        with self.assertRaises(MatchingError):
            self.receive()  # nothing entered
        self.po.status = PurchaseOrder.Status.DRAFT
        self.po.save()
        with self.assertRaises(MatchingError):
            self.receive(widget=1)

    # ---- matching
    def test_invoice_matching_everything_is_matched_and_can_be_approved(self):
        self.receive(widget=10, gadget=5)
        inv = self.invoice()
        self.assertEqual(inv.status, Invoice.Status.MATCHED)
        approve_invoice(inv, self.manager)
        inv.refresh_from_db()
        self.assertEqual(inv.status, Invoice.Status.APPROVED)
        self.assertEqual(inv.decided_by, self.manager)
        self.assertTrue(AuditLog.objects.filter(table_affected='Invoice', action='UPDATE').exists())

    def test_billing_more_than_received_is_a_discrepancy_and_alerts_procurement(self):
        self.receive(widget=8, gadget=5)
        inv = self.invoice()  # bills 10 widgets, only 8 arrived
        self.assertEqual(inv.status, Invoice.Status.DISCREPANCY)
        self.assertIn('Widget: Billed 10 but only 8 received.', inv.match_summary)
        self.assertTrue(
            Notification.objects.filter(
                user=self.procurement, message__contains='does not match'
            ).exists()
        )

    def test_price_mismatch_is_a_discrepancy(self):
        self.receive(widget=10, gadget=5)
        inv = self.invoice(widget=(10, '110.00'))
        self.assertEqual(inv.status, Invoice.Status.DISCREPANCY)
        self.assertIn('differs from the PO price', inv.match_summary)

    def test_billing_more_than_ordered_is_flagged(self):
        self.receive(widget=10, gadget=5)
        inv = self.invoice(widget=(12, '100.00'))
        self.assertEqual(inv.status, Invoice.Status.DISCREPANCY)
        self.assertIn('only 10 were ordered', inv.match_summary)

    def test_invoice_before_delivery_is_held_then_matches_after_receipt(self):
        inv = self.invoice()  # nothing received yet
        self.assertEqual(inv.status, Invoice.Status.DISCREPANCY)
        self.receive(widget=10, gadget=5)
        match_invoice(inv)
        inv.refresh_from_db()
        self.assertEqual(inv.status, Invoice.Status.MATCHED)
        self.assertEqual(inv.match_summary, '')

    def test_partial_invoicing_is_allowed_but_double_billing_is_not(self):
        self.receive(widget=6, gadget=5)
        first = self.invoice('INV-1', widget=(6, '100.00'))
        self.assertEqual(first.status, Invoice.Status.MATCHED)
        # 4 more widgets billed although only 6 were ever received and 6 already billed
        second = self.invoice('INV-2', widget=(4, '100.00'), gadget=(1, '40.00'))
        self.assertEqual(second.status, Invoice.Status.DISCREPANCY)
        self.assertIn('with earlier invoices', second.match_summary)

    def test_rejected_invoice_does_not_count_as_already_billed(self):
        self.receive(widget=10, gadget=5)
        first = self.invoice('INV-1')
        reject_invoice(first, self.procurement, 'Wrong supplier reference')
        second = self.invoice('INV-2')
        self.assertEqual(second.status, Invoice.Status.MATCHED)

    # ---- controls
    def test_same_invoice_number_cannot_be_recorded_twice_for_a_supplier(self):
        self.receive(widget=10, gadget=5)
        self.invoice('INV-1')
        with self.assertRaises(MatchingError):
            self.invoice('inv-1')  # case-insensitive

    def test_discrepancy_cannot_be_approved(self):
        self.receive(widget=8, gadget=5)
        inv = self.invoice()
        with self.assertRaises(MatchingError):
            approve_invoice(inv, self.manager)

    def test_reject_needs_a_reason_and_closed_invoices_are_final(self):
        self.receive(widget=10, gadget=5)
        inv = self.invoice()
        with self.assertRaises(MatchingError):
            reject_invoice(inv, self.procurement, '  ')
        approve_invoice(inv, self.manager)
        with self.assertRaises(MatchingError):
            reject_invoice(inv, self.procurement, 'too late')
        with self.assertRaises(MatchingError):
            match_invoice(inv)

    # ---- separation of duties
    def test_the_person_who_recorded_an_invoice_cannot_approve_it(self):
        self.receive(widget=10, gadget=5)
        lines = {self.w_line.pk: (10, Decimal('100.00')), self.g_line.pk: (5, Decimal('40.00'))}
        # The manager recorded it.
        inv = record_invoice(self.po, self.manager, 'INV-M', date(2026, 10, 1), lines)
        self.assertEqual(inv.status, Invoice.Status.MATCHED)
        with self.assertRaisesMessage(MatchingError, 'someone else must approve'):
            approve_invoice(inv, self.manager)
        other = User.objects.create_user('admin2', password='x', role='ADMIN')
        approve_invoice(inv, other)  # a different approver can
        inv.refresh_from_db()
        self.assertEqual(inv.status, Invoice.Status.APPROVED)

    def test_procurement_and_warehouse_cannot_approve(self):
        self.receive(widget=10, gadget=5)
        inv = self.invoice()
        for user in (self.procurement, self.warehouse):
            with self.assertRaisesMessage(MatchingError, 'Only a Manager or an Admin'):
                approve_invoice(inv, user)
        inv.refresh_from_db()
        self.assertEqual(inv.status, Invoice.Status.MATCHED)

    def test_approvers_are_told_when_an_invoice_matches_but_not_the_recorder(self):
        self.receive(widget=10, gadget=5)
        self.invoice()
        waiting = Notification.objects.filter(message__contains='waiting for your approval')
        self.assertTrue(waiting.filter(user=self.manager).exists())
        self.assertFalse(waiting.filter(user=self.procurement).exists())

    def test_compare_invoice_reports_the_three_figures_per_line(self):
        self.receive(widget=8, gadget=5)
        inv = self.invoice()
        row = next(r for r in compare_invoice(inv) if r['item'] == self.widget)
        self.assertEqual((row['ordered_qty'], row['received_qty'], row['billed_qty']), (10, 8, 10))
        self.assertFalse(row['ok'])


class ThreeWayMatchingViewTests(TestCase):
    """The same flow through the real pages: permissions, forms and redirects."""

    def setUp(self):
        for name, role in [
            ('proc', 'PROCUREMENT'),
            ('wh', 'WAREHOUSE'),
            ('aud', 'AUDITOR'),
            ('mgr', 'MANAGER'),
        ]:
            User.objects.create_user(name, password='pw', role=role)
        category = Category.objects.create(name='Parts')
        supplier = Supplier.objects.create(name='Acme')
        self.item = Inventory.objects.create(
            item_name='Widget',
            category=category,
            sku='W-1',
            quantity_on_hand=0,
        )
        self.po = PurchaseOrder.objects.create(
            supplier=supplier,
            status=PurchaseOrder.Status.SENT,
            requested_by=User.objects.get(username='proc'),
        )

    def login(self, name):
        self.client.logout()
        self.assertTrue(self.client.login(username=name, password='pw'))

    def add_line(self, qty=10, price='100.00'):
        return self.client.post(
            f'/procurement/{self.po.pk}/lines/add/',
            {'item': self.item.pk, 'quantity_ordered': qty, 'unit_price': price},
        )

    def test_full_cycle_through_the_pages(self):
        self.login('proc')
        self.assertRedirects(self.add_line(), f'/procurement/{self.po.pk}/')
        line = self.po.lines.get()
        self.po.refresh_from_db()
        self.assertEqual(self.po.total_value, Decimal('1000.00'))  # total follows the lines

        self.login('wh')  # warehouse staff record the delivery
        page = self.client.get(f'/procurement/{self.po.pk}/receive/')
        self.assertContains(page, 'Enter what arrived')
        resp = self.client.post(
            f'/procurement/{self.po.pk}/receive/',
            {f'qty_{line.pk}': '10', 'delivery_note': 'DN-9'},
        )
        self.assertRedirects(resp, f'/procurement/{self.po.pk}/')
        self.po.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual(
            (self.po.status, self.item.quantity_on_hand),
            (PurchaseOrder.Status.DELIVERED, 10),
        )

        self.login('proc')
        resp = self.client.post(
            f'/procurement/{self.po.pk}/invoices/new/',
            {
                'invoice_number': 'INV-77',
                'invoice_date': '2026-10-05',
                f'qty_{line.pk}': '10',
                f'price_{line.pk}': '100.00',
            },
        )
        invoice = Invoice.objects.get()
        self.assertRedirects(resp, f'/invoices/{invoice.pk}/')
        self.assertEqual(invoice.status, Invoice.Status.MATCHED)
        self.assertContains(self.client.get(f'/invoices/{invoice.pk}/'), 'Three-way comparison')

        # procurement recorded it, so procurement cannot approve it
        page = self.client.get(f'/invoices/{invoice.pk}/')
        self.assertNotContains(page, 'Approve for payment')
        self.assertContains(page, 'Only a Manager or an Admin')
        self.client.post(f'/invoices/{invoice.pk}/approve/')
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.MATCHED)

        self.login('mgr')  # a manager can
        self.assertContains(self.client.get(f'/invoices/{invoice.pk}/'), 'Approve for payment')
        self.client.post(f'/invoices/{invoice.pk}/approve/')
        invoice.refresh_from_db()
        self.assertEqual(
            (invoice.status, invoice.decided_by.username),
            (Invoice.Status.APPROVED, 'mgr'),
        )

    def test_discrepancy_page_explains_the_problem_and_reject_needs_a_reason(self):
        self.login('proc')
        self.add_line()
        line = self.po.lines.get()
        self.client.post(
            f'/procurement/{self.po.pk}/invoices/new/',
            {
                'invoice_number': 'INV-1',
                'invoice_date': '2026-10-05',
                f'qty_{line.pk}': '10',
                f'price_{line.pk}': '120.00',
            },
        )
        invoice = Invoice.objects.get()
        self.assertEqual(invoice.status, Invoice.Status.DISCREPANCY)
        page = self.client.get(f'/invoices/{invoice.pk}/')
        self.assertContains(page, 'does not match')
        self.assertContains(page, 'only 0 received')
        self.assertContains(page, 'differs from the PO price')

        self.client.post(f'/invoices/{invoice.pk}/reject/', {'reason': ''})
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.DISCREPANCY)  # nothing changed
        self.client.post(f'/invoices/{invoice.pk}/reject/', {'reason': 'Wrong price'})
        invoice.refresh_from_db()
        self.assertEqual(
            (invoice.status, invoice.decision_note),
            (Invoice.Status.REJECTED, 'Wrong price'),
        )

    def test_permissions_per_role(self):
        self.login('proc')
        self.add_line()
        line = self.po.lines.get()

        self.login('wh')  # may receive, may not manage lines or invoices
        self.assertEqual(
            self.client.get(f'/procurement/{self.po.pk}/receive/').status_code, 200
        )
        self.assertEqual(
            self.client.get(f'/procurement/{self.po.pk}/lines/add/').status_code, 403
        )
        self.assertEqual(
            self.client.get(f'/procurement/{self.po.pk}/invoices/new/').status_code,
            403,
        )

        self.login('aud')  # read only
        page = self.client.get(f'/procurement/{self.po.pk}/')
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'Record invoice')
        self.assertNotContains(page, 'Receive goods')
        self.assertEqual(
            self.client.post(
                f'/procurement/{self.po.pk}/receive/', {f'qty_{line.pk}': '1'}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                f'/procurement/{self.po.pk}/lines/{line.pk}/delete/'
            ).status_code,
            403,
        )

        self.client.logout()  # anonymous users are sent to log in
        self.assertEqual(self.client.get(f'/procurement/{self.po.pk}/').status_code, 302)

    def test_actions_only_accept_post_and_unknown_actions_do_nothing(self):
        self.login('proc')
        self.add_line()
        line = self.po.lines.get()
        self.client.post(
            f'/procurement/{self.po.pk}/invoices/new/',
            {
                'invoice_number': 'INV-1',
                'invoice_date': '2026-10-05',
                f'qty_{line.pk}': '10',
                f'price_{line.pk}': '100.00',
            },
        )
        invoice = Invoice.objects.get()
        self.assertEqual(self.client.get(f'/invoices/{invoice.pk}/approve/').status_code, 405)
        self.client.post(f'/invoices/{invoice.pk}/delete-everything/')
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.DISCREPANCY)

    def test_bad_input_shows_an_error_instead_of_crashing(self):
        self.login('proc')
        self.add_line()
        line = self.po.lines.get()
        resp = self.client.post(
            f'/procurement/{self.po.pk}/receive/', {f'qty_{line.pk}': 'abc'}
        )
        self.assertContains(resp, 'whole numbers')
        resp = self.client.post(
            f'/procurement/{self.po.pk}/invoices/new/',
            {
                'invoice_number': 'X',
                'invoice_date': 'not-a-date',
                f'qty_{line.pk}': '1',
                f'price_{line.pk}': '100',
            },
        )
        self.assertContains(resp, 'Invoice date is required')
        resp = self.client.post(
            f'/procurement/{self.po.pk}/invoices/new/',
            {
                'invoice_number': 'X',
                'invoice_date': '2026-10-05',
                f'qty_{line.pk}': '1',
                f'price_{line.pk}': 'ten',
            },
        )
        self.assertContains(resp, 'Prices must be numbers')
        self.assertFalse(Invoice.objects.exists())

    def test_lines_cannot_change_after_delivery_and_invoice_list_filters(self):
        self.login('proc')
        self.add_line()
        line = self.po.lines.get()
        self.client.post(f'/procurement/{self.po.pk}/receive/', {f'qty_{line.pk}': '4'})
        self.client.post(f'/procurement/{self.po.pk}/lines/{line.pk}/delete/')
        self.assertTrue(self.po.lines.exists())  # delivered line is protected
        self.client.post(
            f'/procurement/{self.po.pk}/invoices/new/',
            {
                'invoice_number': 'INV-1',
                'invoice_date': '2026-10-05',
                f'qty_{line.pk}': '9',
                f'price_{line.pk}': '100',
            },
        )
        # The table row, not the bell notification.
        row_link = f'href="/invoices/{Invoice.objects.get().pk}/"'
        self.assertContains(self.client.get('/invoices/?status=DISCREPANCY'), row_link)
        self.assertNotContains(self.client.get('/invoices/?status=APPROVED'), row_link)

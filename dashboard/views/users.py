"""Application-level account management for IIAMS administrators."""

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404, redirect, render

from dashboard.forms import ManagedSetPasswordForm, ManagedUserCreationForm, ManagedUserEditForm
from dashboard.permissions import can_access
from users.models import Department

User = get_user_model()


@can_access('ADMIN')
def users_page(request):
    return render(request, 'dashboard/users.html', {
        'section': 'users',
        'users': User.objects.select_related('department').all(),
        'departments': Department.objects.all(),
    })


@can_access('ADMIN')
def user_create(request):
    form = ManagedUserCreationForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        messages.success(request, f'Account for {user.username} was created.')
        return redirect('users')
    return render(request, 'dashboard/user_form.html', {'form': form, 'page_title': 'Add user'})


@can_access('ADMIN')
def user_edit(request, pk):
    target = get_object_or_404(User, pk=pk)
    form = ManagedUserEditForm(request.POST or None, instance=target)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'Account for {target.username} was updated.')
        return redirect('users')
    return render(request, 'dashboard/user_form.html', {
        'form': form, 'page_title': f'Edit user · {target.username}', 'target_user': target,
    })


@can_access('ADMIN')
def user_password_reset(request, pk):
    target = get_object_or_404(User, pk=pk)
    form = ManagedSetPasswordForm(target, request.POST or None)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'Password for {target.username} was reset.')
        return redirect('users')
    return render(request, 'dashboard/user_form.html', {
        'form': form, 'page_title': f'Reset password · {target.username}', 'target_user': target,
    })

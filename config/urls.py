from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from apps.core import api as core, crud, public
from apps.crm import api as crm
from apps.finance import api as finance
from apps.menu import api as menu
from apps.purchasing import api as purchasing
from apps.sales import api as sales
from apps.salon import api as salon, bookings, prices
from apps.stock import api as stock
from apps.team import api as team

API = {
    'pulse': core.pulse, 'switch': core.switch, 'people': core.people, 'staff': core.staff, 'profile': core.profile, 'config': core.config, 'settings': core.settings_now, 'audit': core.audits, 'home': core.home,
    'crud/<slug:name>': crud.collection, 'crud/<slug:name>/<int:pk>/delete': crud.remove,
    'salon': salon.state, 'salon/serve': salon.serve, 'comandero/qr': salon.phone_qr, 'orders/send': salon.send, 'orders/open': salon.open_table, 'orders/<int:pk>/price': prices.ask, 'prices': prices.requests, 'prices/history': prices.history, 'prices/<int:pk>/<slug:action>': prices.decide, 'orders/<int:pk>/checkout': sales.checkout, 'orders/<int:pk>/qr': salon.bill_qr,
    'orders/<int:pk>/<slug:action>': salon.order_action, 'lines/<int:pk>/void': salon.void, 'lines/<int:pk>/fire': salon.fire, 'lines/<int:pk>/return': salon.give_back, 'tables/<int:pk>/clean': salon.table_clean, 'layout': salon.layout, 'tables/qr': salon.table_qr,
    'bookings': bookings.bookings, 'bookings/<int:pk>/<slug:action>': bookings.booking_action,
    'kitchen': salon.kitchen, 'kitchen/metrics': salon.kitchen_metrics, 'kitchen/recipe/<int:pk>': salon.kitchen_recipe, 'kitchen/advance': salon.kitchen_advance, 'kitchen/undo': salon.kitchen_undo, 'kitchen/seen': salon.kitchen_seen,
    'menu': menu.menu, 'menu/engineering': menu.engineering, 'menu/<int:pk>/pause': menu.pause, 'menu/<int:pk>/image': menu.image, 'menu/group': menu.save_group, 'menu/combo': menu.save_combo, 'menu/varieties': menu.varieties, 'menu/option/<int:pk>': menu.pause_option, 'menu/public': menu.public_menu, 'menu/order': menu.order_categories, 'menu/category/<int:pk>/image': menu.category_image, 'recipe/<slug:kind>/<int:pk>': menu.recipe,
    'stock': stock.items, 'stock/movements': stock.movements, 'stock/compare': stock.compare, 'stock/insights': stock.insights, 'stock/initial': stock.initial, 'stock/waste': stock.waste, 'stock/counts': stock.counts, 'stock/counts/<int:pk>': stock.count,
    'stock/productions': stock.productions, 'stock/productions/<int:pk>': stock.production_done,
    'notices': sales.notices, 'shift/mine': sales.my_shift,
    'sales': sales.sales, 'sales/tips': sales.tips, 'sales/<int:pk>/ticket.pdf': sales.ticket, 'sales/<int:pk>/<slug:action>': sales.sale_action, 'cash': sales.cash, 'cash/<int:pk>': sales.cash_detail, 'registers': sales.registers, 'coupon': sales.coupon, 'tips/mine': sales.my_tips, 'tips/<int:pk>/pay': sales.pay_tip,
    'purchasing/suggestions': purchasing.suggestions, 'purchasing/orders': purchasing.orders, 'purchasing/orders/<int:pk>/<slug:action>': purchasing.order_action,
    'purchasing/prices': purchasing.prices, 'purchasing/bills': purchasing.bills, 'purchasing/meta': purchasing.meta, 'purchasing/bills/<int:pk>/<slug:action>': purchasing.bill_action, 'bills/pay': purchasing.pay_bills, 'bills/<int:pk>/pay': purchasing.pay_bill,
    'team/roster': team.roster, 'team/copy': team.copy_week, 'team/checklists': team.checklists, 'team/history': team.history, 'team/bonuses': team.bonuses,
    'crm/customers': crm.customers, 'crm/customers/<int:pk>': crm.customer, 'crm/campaign': crm.campaign, 'crm/surveys': crm.surveys,
    'finance/pnl': finance.pnl, 'finance/reconcile': finance.reconcile, 'finance/import': finance.import_deposits, 'finance/cashflow': finance.cashflow,
}

urlpatterns = [
    path('', core.shell), path('comandero/', core.comandero),
    path('entrar/', LoginView.as_view(redirect_authenticated_user=True), name='login'),
    path('salir/', LogoutView.as_view(), name='logout'),
    path('admin/', admin.site.urls),
    *[path(f'api/{route}', view) for route, view in API.items()],
    path('carta/', public.menu_page), path('carta/estado', public.menu_state),
    path('m/<str:token>/', public.menu_page), path('m/<str:token>/estado', public.menu_state), path('m/<str:token>/<slug:action>', public.menu_action),
    path('c/<str:token>/', public.bill_page), path('c/<str:token>/estado', public.bill_state), path('c/<str:token>/cuenta.pdf', public.bill_pdf), path('c/<str:token>/<slug:action>', public.bill_action),
]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

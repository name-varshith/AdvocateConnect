from django.shortcuts import get_object_or_404, render

from .models import Advocate


def _filtered_advocates(request):
    advocates = Advocate.objects.all().order_by('name')
    district = request.GET.get('district', '').strip()
    city = request.GET.get('city', '').strip()
    practice_area = request.GET.get('practice_area', '').strip()

    if district:
        advocates = advocates.filter(district__icontains=district)
    if city:
        advocates = advocates.filter(city__icontains=city)
    if practice_area in dict(Advocate.PRACTICE_CHOICES):
        advocates = advocates.filter(practice_area=practice_area)

    return advocates, district, city, practice_area


def home(request):
    advocates, district, city, practice_area = _filtered_advocates(request)
    return render(request, 'home.html', {
        'advocates': advocates,
        'district': district,
        'city': city,
        'practice_area': practice_area,
        'practice_choices': Advocate.PRACTICE_CHOICES,
    })


def advocate_detail(request, pk):
    advocate = get_object_or_404(Advocate, pk=pk)
    return render(request, 'advocates/detail.html', {'advocate': advocate})

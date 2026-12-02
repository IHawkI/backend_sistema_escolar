from collections import Counter

from rest_framework import generics
from rest_framework import permissions
from rest_framework.response import Response

from sistema_escolar_backend.models import Administradores, Alumnos, Maestros
from sistema_escolar_backend.views.comun import prohibido, rol_de

# Roles que pueden consultar las estadísticas (son datos agregados, sin información personal)
ROLES_PERMITIDOS = ("administrador", "maestro")
LIMITE_MATERIAS = 8

# Rangos de edad del histograma: (etiqueta, edad mínima, edad máxima)
RANGOS_EDAD = (
    ("17 o menos", 0, 17),
    ("18-20", 18, 20),
    ("21-23", 21, 23),
    ("24-26", 24, 26),
    ("27-29", 27, 29),
    ("30 o más", 30, 200),
)


def contar_por_rango_edad(edades):
    # Devuelve el total de edades que cae en cada rango, respetando el orden de RANGOS_EDAD
    return [
        {"etiqueta": etiqueta, "total": sum(1 for e in edades if minimo <= e <= maximo)}
        for etiqueta, minimo, maximo in RANGOS_EDAD
    ]


class EstadisticasView(generics.GenericAPIView):
    # GET /estadisticas/: datos agregados que alimentan las gráficas del dashboard
    permission_classes = (permissions.IsAuthenticated,)

    def get(self, request, *args, **kwargs):
        if rol_de(request.user) not in ROLES_PERMITIDOS:
            return prohibido("No tienes permiso para consultar las estadísticas")

        # Solo cuentan los usuarios activos, igual que en los listados
        administradores = Administradores.objects.filter(user__is_active=True)
        maestros = Maestros.objects.filter(user__is_active=True)
        alumnos = Alumnos.objects.filter(user__is_active=True)

        # set(): una materia repetida en un mismo maestro cuenta una sola vez
        materias = Counter(
            materia
            for lista in maestros.values_list("materias_array", flat=True)
            for materia in (set(lista) if isinstance(lista, list) else [])
        )
        areas = Counter(a for a in maestros.values_list("area_investigacion", flat=True) if a)
        edades = [e for e in alumnos.values_list("edad", flat=True) if e is not None and e >= 0]

        return Response({
            "usuarios_por_rol": {
                "administradores": administradores.count(),
                "maestros": maestros.count(),
                "alumnos": alumnos.count(),
            },
            "materias_mas_impartidas": [
                {"etiqueta": materia, "total": total}
                for materia, total in materias.most_common(LIMITE_MATERIAS)
            ],
            "maestros_por_area": [
                {"etiqueta": area, "total": total} for area, total in areas.most_common()
            ],
            "alumnos_por_edad": contar_por_rango_edad(edades),
        }, 200)

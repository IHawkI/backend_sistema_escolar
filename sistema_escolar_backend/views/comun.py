from datetime import datetime

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

CAMPOS_USUARIO = ["first_name", "last_name", "email", "password"]


def campos_faltantes(data, campos):
    return [c for c in campos if data.get(c) in (None, "")]


def respuesta_faltantes(data, campos):
    # Devuelve un 400 con los campos que faltan, o None si todo viene completo
    faltan = campos_faltantes(data, campos)
    if faltan:
        return Response({"message": "Faltan campos obligatorios: " + ", ".join(faltan)}, 400)
    return None


def a_fecha(valor):
    # Convierte "2000-01-01" o ISO 8601 a datetime con zona horaria.
    # Lanza ValueError si la fecha es inválida
    if valor in (None, ""):
        return None
    fecha = parse_datetime(str(valor))
    if fecha is None:
        solo_fecha = parse_date(str(valor))
        if solo_fecha is None:
            raise ValueError("Fecha inválida: " + str(valor))
        fecha = datetime.combine(solo_fecha, datetime.min.time())
    if timezone.is_naive(fecha):
        fecha = timezone.make_aware(fecha)
    return fecha


def mayusculas(valor):
    return valor.upper() if isinstance(valor, str) else valor


def filtrar_y_ordenar(queryset, params, campos_busqueda, filtros, orden_permitido, orden_default="id"):
    """
    Aplica búsqueda, filtros y ordenamiento usando los query params de la petición.

    - campos_busqueda: lista de campos del ORM donde buscar con ?search=texto
    - filtros: dict {parametro_url: lookup_orm}, ej. {"edad_min": "edad__gte"}
    - orden_permitido: dict {nombre_publico: campo_orm}, ej. {"nombre": "user__first_name"}
    - ?ordering=nombre (ascendente) o ?ordering=-nombre (descendente)
    """
    # Búsqueda general (OR entre varios campos)
    texto = (params.get("search") or "").strip()
    if texto:
        condicion = Q()
        for campo in campos_busqueda:
            condicion |= Q(**{campo + "__icontains": texto})
        queryset = queryset.filter(condicion)

    # Filtros específicos (AND entre ellos)
    for parametro, lookup in filtros.items():
        valor = params.get(parametro)
        if valor in (None, ""):
            continue
        try:
            queryset = queryset.filter(**{lookup: valor})
        except (ValueError, TypeError, DjangoValidationError):
            raise ValidationError({parametro: "Valor inválido: " + str(valor)})

    # Ordenamiento (solo campos de la lista blanca; acepta varios separados por coma)
    pedido = (params.get("ordering") or "").strip()
    campos_orden = []
    for item in [o.strip() for o in pedido.split(",") if o.strip()]:
        descendente = item.startswith("-")
        nombre = item.lstrip("-")
        if nombre not in orden_permitido:
            raise ValidationError({"ordering": "Campo no permitido: " + nombre +
                                   ". Opciones: " + ", ".join(orden_permitido)})
        campos_orden.append(("-" if descendente else "") + orden_permitido[nombre])
    # "id" al final para que el orden sea estable cuando hay empates
    return queryset.order_by(*campos_orden, orden_default)

# ---- Helpers para consultar, editar y eliminar usuarios ----

ROL_ADMIN = "administrador"


def rol_de(user):
    # Nombre del grupo (rol) del usuario, o None si no tiene
    grupo = user.groups.first()
    return grupo.name if grupo else None


def es_admin(user):
    return rol_de(user) == ROL_ADMIN


def puede_gestionar(request_user, user_objetivo):
    # Un administrador gestiona a cualquiera; los demás solo su propia cuenta
    return es_admin(request_user) or request_user.id == user_objetivo.id


def sin_permiso(mensaje="No tienes permisos para realizar esta acción"):
    return Response({"message": mensaje}, 403)


def id_de_peticion(request):
    # GET y DELETE mandan ?id=, PUT lo manda en el cuerpo. Devuelve None si no es un entero
    valor = request.query_params.get("id") or request.data.get("id")
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def actualizar_usuario(user, data):
    # El correo (username) no se edita; solo nombre y apellidos
    for campo in ("first_name", "last_name"):
        valor = data.get(campo)
        if valor not in (None, ""):
            setattr(user, campo, valor)
    user.save()


def prohibido(mensaje):
    return Response({"message": mensaje}, 403)


def id_valido(valor):
    # Devuelve el id como entero, o None si falta o no es un número válido
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def buscar_perfil(modelo, id_registro):
    # Perfil activo por id, o (None, respuesta de error) si el id es inválido o no existe
    id_registro = id_valido(id_registro)
    if id_registro is None:
        return None, Response({"message": "El id es obligatorio y debe ser numérico"}, 400)
    perfil = modelo.objects.select_related("user").filter(id=id_registro, user__is_active=True).first()
    if perfil is None:
        return None, Response({"message": "Registro no encontrado"}, 404)
    return perfil, None

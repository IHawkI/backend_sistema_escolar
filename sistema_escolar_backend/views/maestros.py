from django.db.models import *
from django.db import transaction
from sistema_escolar_backend.serializers import UserSerializer
from sistema_escolar_backend.serializers import *
from sistema_escolar_backend.models import *
from rest_framework import permissions
from rest_framework import generics
from rest_framework import status
from rest_framework.response import Response
from django.contrib.auth.models import Group
from django.shortcuts import get_object_or_404
from django.utils import timezone
from sistema_escolar_backend.views.comun import (
    CAMPOS_USUARIO, respuesta_faltantes, a_fecha, mayusculas, filtrar_y_ordenar,
    es_admin, puede_gestionar, sin_permiso, id_de_peticion, actualizar_usuario
)

ROL = "maestro"

class MaestrosAll(generics.CreateAPIView):
    #Obtener todos los maestros
    # Necesita permisos de autenticación de usuario para poder acceder a la petición
    permission_classes = (permissions.IsAuthenticated,)
    def get(self, request, *args, **kwargs):
        maestros = filtrar_y_ordenar(
            Maestros.objects.filter(user__is_active=True).select_related("user"),
            request.query_params,
            campos_busqueda=["user__first_name", "user__last_name", "user__email",
                             "id_trabajador", "rfc", "cubiculo", "area_investigacion"],
            filtros={
                "id_trabajador": "id_trabajador__icontains",
                "area_investigacion": "area_investigacion__icontains",
                "cubiculo": "cubiculo__icontains",
                "edad": "edad",
                "edad_min": "edad__gte",
                "edad_max": "edad__lte",
            },
            orden_permitido={
                "id": "id",
                "nombre": "user__first_name",
                "apellido": "user__last_name",
                "email": "user__email",
                "id_trabajador": "id_trabajador",
                "area_investigacion": "area_investigacion",
                "edad": "edad",
                "creation": "creation",
            },
        )
        lista = MaestroSerializer(maestros, many=True).data
        return Response(lista, 200)
    
def maestro_activo(request):
    # Busca el maestro indicado en la petición; 404 si no existe
    return get_object_or_404(Maestros.objects.select_related("user"),
                             id=id_de_peticion(request), user__is_active=True)

class MaestrosView(generics.CreateAPIView):
    # Permisos por método (sobrescribe el comportamiento default)
    # Verifica que el usuario esté autenticado para las peticiones GET, PUT y DELETE
    def get_permissions(self):
        if self.request.method in ['GET', 'PUT', 'DELETE']:
            return [permissions.IsAuthenticated()]
        return []  # POST no requiere autenticación

    #Registrar nuevo usuario maestro
    @transaction.atomic
    def post(self, request, *args, **kwargs):
        user = UserSerializer(data=request.data)
        if user.is_valid():
            error = respuesta_faltantes(request.data, CAMPOS_USUARIO)
            if error:
                return error
            first_name = request.data['first_name']
            last_name = request.data['last_name']
            email = request.data['email']
            password = request.data['password']
            materias = request.data.get("materias_array", [])
            if not isinstance(materias, list):
                return Response({"message": "materias_array debe ser una lista"}, 400)
            try:
                fecha_nacimiento = a_fecha(request.data.get("fecha_nacimiento"))
            except ValueError as e:
                return Response({"message": str(e)}, 400)
            if User.objects.filter(Q(email=email) | Q(username=email)).exists():
                return Response({"message":"El usuario "+email+" ya está registrado"},400)
            user = User.objects.create( username = email,
                                        email = email,
                                        first_name = first_name,
                                        last_name = last_name,
                                        is_active = True)
            user.set_password(password)
            user.save()

            # El rol lo define el servidor, no el cliente
            group, created = Group.objects.get_or_create(name=ROL)
            group.user_set.add(user)
            #Create a profile for the user
            maestro = Maestros.objects.create(user=user,
                                            id_trabajador= request.data.get("id_trabajador"),
                                            fecha_nacimiento= fecha_nacimiento,
                                            telefono= request.data.get("telefono"),
                                            rfc= mayusculas(request.data.get("rfc")),
                                            cubiculo= request.data.get("cubiculo"),
                                            edad= request.data.get("edad"),
                                            area_investigacion= request.data.get("area_investigacion"),
                                            materias_array = materias)
            return Response({"Maestro creado con ID= ": maestro.id }, 201)
        return Response(user.errors, status=status.HTTP_400_BAD_REQUEST)

    #Obtener un maestro por ID (?id=): el administrador o el propio maestro
    def get(self, request, *args, **kwargs):
        maestro = maestro_activo(request)
        if not puede_gestionar(request.user, maestro.user):
            return sin_permiso()
        return Response(MaestroSerializer(maestro).data, 200)

    #Actualizar los datos de un maestro (el id viene en el cuerpo)
    @transaction.atomic
    def put(self, request, *args, **kwargs):
        maestro = maestro_activo(request)
        if not puede_gestionar(request.user, maestro.user):
            return sin_permiso()

        if "materias_array" in request.data:
            if not isinstance(request.data["materias_array"], list):
                return Response({"message": "materias_array debe ser una lista"}, 400)
            maestro.materias_array = request.data["materias_array"]
        if "fecha_nacimiento" in request.data:
            try:
                maestro.fecha_nacimiento = a_fecha(request.data["fecha_nacimiento"])
            except ValueError as e:
                return Response({"message": str(e)}, 400)

        actualizar_usuario(maestro.user, request.data)
        campos = {"id_trabajador": None, "telefono": None, "rfc": mayusculas,
                  "cubiculo": None, "edad": None, "area_investigacion": None}
        for campo, transformar in campos.items():
            if campo in request.data:
                valor = request.data[campo]
                setattr(maestro, campo, transformar(valor) if transformar else valor)
        maestro.update = timezone.now()
        maestro.save()
        return Response({"message": "Maestro actualizado correctamente",
                         "maestro": MaestroSerializer(maestro).data}, 200)

    #Eliminar un maestro (?id=): se borra el usuario y, en cascada, su perfil
    @transaction.atomic
    def delete(self, request, *args, **kwargs):
        if not es_admin(request.user):
            return sin_permiso("Solo un administrador puede eliminar maestros")
        maestro = maestro_activo(request)
        maestro.user.delete()
        return Response({"message": "Maestro eliminado correctamente"}, 200)

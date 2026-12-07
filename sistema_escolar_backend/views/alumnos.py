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

ROL = "alumno"

class AlumnosAll(generics.CreateAPIView):
    #Obtener todos los alumnos
    permission_classes = (permissions.IsAuthenticated,)
    def get(self, request, *args, **kwargs):
        alumnos = filtrar_y_ordenar(
            Alumnos.objects.filter(user__is_active=True).select_related("user"),
            request.query_params,
            campos_busqueda=["user__first_name", "user__last_name", "user__email",
                             "matricula", "curp", "rfc", "ocupacion"],
            filtros={
                "matricula": "matricula__icontains",
                "ocupacion": "ocupacion__icontains",
                "edad": "edad",
                "edad_min": "edad__gte",
                "edad_max": "edad__lte",
            },
            orden_permitido={
                "id": "id",
                "nombre": "user__first_name",
                "apellido": "user__last_name",
                "email": "user__email",
                "matricula": "matricula",
                "edad": "edad",
                "creation": "creation",
            },
        )
        lista = AlumnoSerializer(alumnos, many=True).data
        return Response(lista, 200)

def alumno_activo(request):
    # Busca el alumno indicado en la petición; 404 si no existe
    return get_object_or_404(Alumnos.objects.select_related("user"),
                             id=id_de_peticion(request), user__is_active=True)

class AlumnosView(generics.CreateAPIView):
    # Permisos por método (sobrescribe el comportamiento default)
    def get_permissions(self):
        if self.request.method in ['GET', 'PUT', 'DELETE']:
            return [permissions.IsAuthenticated()]
        return []  # POST no requiere autenticación

    #Registrar nuevo usuario alumno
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

            alumno = Alumnos.objects.create(user=user,
                                            matricula= request.data.get("matricula"),
                                            curp= mayusculas(request.data.get("curp")),
                                            rfc= mayusculas(request.data.get("rfc")),
                                            fecha_nacimiento= fecha_nacimiento,
                                            edad= request.data.get("edad"),
                                            telefono= request.data.get("telefono"),
                                            ocupacion= request.data.get("ocupacion"))
            return Response({"Alumno creado con ID= ": alumno.id }, 201)
        return Response(user.errors, status=status.HTTP_400_BAD_REQUEST)

    #Obtener un alumno por ID (?id=): el administrador o el propio alumno
    def get(self, request, *args, **kwargs):
        alumno = alumno_activo(request)
        if not puede_gestionar(request.user, alumno.user):
            return sin_permiso()
        return Response(AlumnoSerializer(alumno).data, 200)

    #Actualizar los datos de un alumno (el id viene en el cuerpo)
    @transaction.atomic
    def put(self, request, *args, **kwargs):
        alumno = alumno_activo(request)
        if not puede_gestionar(request.user, alumno.user):
            return sin_permiso()

        if "fecha_nacimiento" in request.data:
            try:
                alumno.fecha_nacimiento = a_fecha(request.data["fecha_nacimiento"])
            except ValueError as e:
                return Response({"message": str(e)}, 400)

        actualizar_usuario(alumno.user, request.data)
        campos = {"matricula": None, "curp": mayusculas, "rfc": mayusculas,
                  "edad": None, "telefono": None, "ocupacion": None}
        for campo, transformar in campos.items():
            if campo in request.data:
                valor = request.data[campo]
                setattr(alumno, campo, transformar(valor) if transformar else valor)
        alumno.update = timezone.now()
        alumno.save()
        return Response({"message": "Alumno actualizado correctamente",
                         "alumno": AlumnoSerializer(alumno).data}, 200)

    #Eliminar un alumno (?id=): se borra el usuario y, en cascada, su perfil
    @transaction.atomic
    def delete(self, request, *args, **kwargs):
        if not es_admin(request.user):
            return sin_permiso("Solo un administrador puede eliminar alumnos")
        alumno = alumno_activo(request)
        alumno.user.delete()
        return Response({"message": "Alumno eliminado correctamente"}, 200)

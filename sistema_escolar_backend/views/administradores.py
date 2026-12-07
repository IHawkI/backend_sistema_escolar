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
from rest_framework.authtoken.models import Token
from sistema_escolar_backend.views.comun import (
    CAMPOS_USUARIO, respuesta_faltantes, mayusculas, filtrar_y_ordenar,
    es_admin, sin_permiso, id_de_peticion, actualizar_usuario
)

ROL = "administrador"

class AdminAll(generics.CreateAPIView):
    #Esta función es esencial para todo donde se requiera autorización de inicio de sesión (token)
    permission_classes = (permissions.IsAuthenticated,)
    # Invocamos la petición GET para obtener todos los administradores
    def get(self, request, *args, **kwargs):
        admin = filtrar_y_ordenar(
            Administradores.objects.filter(user__is_active=True).select_related("user"),
            request.query_params,
            campos_busqueda=["user__first_name", "user__last_name", "user__email",
                             "clave_admin", "rfc", "ocupacion"],
            filtros={
                "clave_admin": "clave_admin__icontains",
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
                "clave_admin": "clave_admin",
                "edad": "edad",
                "creation": "creation",
            },
        )
        lista = AdminSerializer(admin, many=True).data
        return Response(lista, 200)

def admin_activo(request):
    # Busca el administrador (no desactivado) indicado en la petición; 404 si no existe
    return get_object_or_404(Administradores.objects.select_related("user"),
                             id=id_de_peticion(request), user__is_active=True)

class AdminView(generics.CreateAPIView):
    # Permisos por método (sobrescribe el comportamiento default)
    # Verifica que el usuario esté autenticado para las peticiones GET, PUT y DELETE
    def get_permissions(self):
        if self.request.method in ['GET', 'PUT', 'DELETE']:
            return [permissions.IsAuthenticated()]
        return []  # POST no requiere autenticación

    #Registrar nuevo usuario
    @transaction.atomic
    def post(self, request, *args, **kwargs):

        # Serializamos los datos de autenticación del administrador para volverlo de nuevo JSON
        user = UserSerializer(data=request.data)
        
        if user.is_valid():
            error = respuesta_faltantes(request.data, CAMPOS_USUARIO)
            if error:
                return error
            #Grabar datos del usuario --- esto va en la tabla authUser
            first_name = request.data['first_name']
            last_name = request.data['last_name']
            email = request.data['email']
            password = request.data['password']
            #Valida si existe el usuario o bien el email registrado
            if User.objects.filter(Q(email=email) | Q(username=email)).exists():
                return Response({"message":"El usuario "+email+" ya está registrado"},400)

            #Función para mandar a registrar a la BD
            user = User.objects.create( username = email,
                                        email = email,
                                        first_name = first_name,
                                        last_name = last_name,
                                        is_active = True)

            #Cifrar la contraseña
            user.set_password(password)
            user.save()

            #Se guarda en la BD el rol -> Administrador (lo define el servidor, no el cliente)
            group, created = Group.objects.get_or_create(name=ROL)
            group.user_set.add(user)

            #Almacenar los datos adicionales del administrador
            admin = Administradores.objects.create(user=user,
                                            clave_admin= request.data.get("clave_admin"),
                                            telefono= request.data.get("telefono"),
                                            rfc= mayusculas(request.data.get("rfc")),
                                            edad= request.data.get("edad"),
                                            ocupacion= request.data.get("ocupacion"))

            return Response({"Administrador creado correctamente": admin.id }, 201)

        return Response(user.errors, status=status.HTTP_400_BAD_REQUEST)

    #Obtener un administrador por ID (?id=)
    def get(self, request, *args, **kwargs):
        if not es_admin(request.user):
            return sin_permiso()
        admin = admin_activo(request)
        return Response(AdminSerializer(admin).data, 200)

    #Actualizar los datos de un administrador (el id viene en el cuerpo)
    @transaction.atomic
    def put(self, request, *args, **kwargs):
        if not es_admin(request.user):
            return sin_permiso()
        admin = admin_activo(request)
        actualizar_usuario(admin.user, request.data)

        campos = {"clave_admin": None, "telefono": None, "rfc": mayusculas,
                  "edad": None, "ocupacion": None}
        for campo, transformar in campos.items():
            if campo in request.data:
                valor = request.data[campo]
                setattr(admin, campo, transformar(valor) if transformar else valor)
        admin.update = timezone.now()
        admin.save()
        return Response({"message": "Administrador actualizado correctamente",
                         "admin": AdminSerializer(admin).data}, 200)

    #Eliminar un administrador: no se borra, se desactiva su usuario (?id=)
    @transaction.atomic
    def delete(self, request, *args, **kwargs):
        if not es_admin(request.user):
            return sin_permiso()
        admin = admin_activo(request)
        if admin.user_id == request.user.id:
            return Response({"message": "No puedes eliminar tu propia cuenta"}, 400)
        admin.user.is_active = False
        admin.user.save()
        # Cierra cualquier sesión abierta del administrador desactivado
        Token.objects.filter(user=admin.user).delete()
        return Response({"message": "Administrador eliminado correctamente"}, 200)

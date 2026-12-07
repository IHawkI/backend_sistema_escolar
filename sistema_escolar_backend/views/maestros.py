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
from django.utils import timezone
from sistema_escolar_backend.views.comun import (
    filtrar_y_ordenar, CAMPOS_USUARIO, respuesta_faltantes, a_fecha, mayusculas, rol_de, prohibido, buscar_perfil
)

ROL = "maestro"
ROL_ADMIN = "administrador"

def puede_gestionar(user, maestro):
    # Un administrador gestiona a cualquier maestro; un maestro solo su propio registro
    return rol_de(user) == ROL_ADMIN or (rol_de(user) == ROL and maestro.user_id == user.id)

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
                "area_investigacion": "area_investigacion__icontains",
                "cubiculo": "cubiculo__icontains",
            },
            orden_permitido={
                "id": "id",
                "id_trabajador": "id_trabajador",
                "nombre": "user__first_name",
                "apellido": "user__last_name",
                "email": "user__email",
                "cubiculo": "cubiculo",
                "area_investigacion": "area_investigacion",
                "fecha_nacimiento": "fecha_nacimiento",
                "creation": "creation",
            },
        )
        lista = MaestroSerializer(maestros, many=True).data
        return Response(lista, 200)
    
class MaestrosView(generics.CreateAPIView):
    # Permisos por método (sobrescribe el comportamiento default)
    # Verifica que el usuario esté autenticado para las peticiones GET, PUT y DELETE
    def get_permissions(self):
        if self.request.method in ['GET', 'PUT', 'DELETE']:
            return [permissions.IsAuthenticated()]
        return []  # POST no requiere autenticación

    #Obtener un maestro por id (GET /maestros/?id=)
    def get(self, request, *args, **kwargs):
        maestro, error = buscar_perfil(Maestros, request.query_params.get("id"))
        if error:
            return error
        if not puede_gestionar(request.user, maestro):
            return prohibido("No tienes permiso para ver este maestro")
        return Response(MaestroSerializer(maestro).data, 200)

    #Actualizar datos de un maestro (PUT /maestros/); el email y la contraseña no se modifican
    @transaction.atomic
    def put(self, request, *args, **kwargs):
        maestro, error = buscar_perfil(Maestros, request.data.get("id"))
        if error:
            return error
        if not puede_gestionar(request.user, maestro):
            return prohibido("No tienes permiso para editar este maestro")
        error = respuesta_faltantes(request.data, ["first_name", "last_name"])
        if error:
            return error
        materias = request.data.get("materias_array", maestro.materias_array)
        if not isinstance(materias, list):
            return Response({"message": "materias_array debe ser una lista"}, 400)
        try:
            fecha_nacimiento = a_fecha(request.data.get("fecha_nacimiento")) or maestro.fecha_nacimiento
        except ValueError as e:
            return Response({"message": str(e)}, 400)

        maestro.user.first_name = request.data["first_name"]
        maestro.user.last_name = request.data["last_name"]
        maestro.user.save()

        maestro.id_trabajador = request.data.get("id_trabajador", maestro.id_trabajador)
        maestro.fecha_nacimiento = fecha_nacimiento
        maestro.telefono = request.data.get("telefono", maestro.telefono)
        maestro.rfc = mayusculas(request.data.get("rfc", maestro.rfc))
        maestro.cubiculo = request.data.get("cubiculo", maestro.cubiculo)
        maestro.edad = request.data.get("edad", maestro.edad)
        maestro.area_investigacion = request.data.get("area_investigacion", maestro.area_investigacion)
        maestro.materias_array = materias
        maestro.update = timezone.now()
        maestro.save()
        return Response({"message": "Maestro actualizado correctamente", "maestro": MaestroSerializer(maestro).data}, 200)

    #Eliminar por completo un maestro y su usuario (DELETE /maestros/?id=)
    @transaction.atomic
    def delete(self, request, *args, **kwargs):
        maestro, error = buscar_perfil(Maestros, request.query_params.get("id"))
        if error:
            return error
        if not puede_gestionar(request.user, maestro):
            return prohibido("No tienes permiso para eliminar este maestro")
        # Al borrar el User se eliminan en cascada su perfil y su token
        maestro.user.delete()
        return Response({"message": "Maestro eliminado correctamente"}, 200)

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

from datetime import timedelta

from django.db import connection
from django.utils import timezone
from rest_framework import generics, status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.decorators import action
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    Comida,
    Ejercicio,
    MensajeContacto,
    PerfilUsuario,
    Plan,
    PlanComida,
    RegistroComidaPlan,
    RegistroEjercicio,
    Rol,
    Rutina,
    Usuario,
    UsuarioPlan,
    UsuarioRutina,
    HistorialPeso,
)
from .permissions import (
    IsAdminOrNutritionistRole,
    IsAdminRole,
    IsAuthenticatedReadOrStaffRoleWrite,
    IsSelfOrAdminRole,
    user_has_role,
)
from .serializers import (
    ComidaSerializer,
    ContactoSerializer,
    LoginSerializer,
    NutricionistaCreateSerializer,
    PerfilUsuarioSerializer,
    PlanComidaReadSerializer,
    PlanComidaSerializer,
    PlanDetalleReadSerializer,
    PlanSerializer,
    RolSerializer,
    UsuarioPlanReadSerializer,
    UsuarioPlanDetalleReadSerializer,
    UsuarioPlanSerializer,
    UsuarioReadSerializer,
    UsuarioRutinaReadSerializer,
    UsuarioSerializer,
    HistorialPesoSerializer,
)
from .recommendations import (
    actualizar_rutina_usuario,
    es_rutina_profesional,
    obtener_revision_requerida,
)
from .nutrition_recommendations import (
    actualizar_plan_alimenticio_usuario,
    obtener_revision_alimentaria_requerida,
)


class LoginView(GenericAPIView):
    permission_classes = [AllowAny]
    serializer_class = LoginSerializer

    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        usuario = serializer.validated_data['usuario']
        token, _ = Token.objects.get_or_create(user=usuario)

        return Response({
            'token': token.key,
            'usuario': UsuarioReadSerializer(usuario).data,
        }, status=status.HTTP_200_OK)


class RegisterView(GenericAPIView):
    permission_classes = [AllowAny]
    serializer_class = UsuarioSerializer

    def post(self, request):
        data = request.data.copy()

        # Siempre forzar rol 'usuario' en el registro publico
        rol_usuario, _ = Rol.objects.get_or_create(nombre_rol='usuario')
        data['id_rol'] = rol_usuario.id_rol

        serializer = self.get_serializer(data=data)
        serializer.is_valid(raise_exception=True)
        usuario = serializer.save()
        token, _ = Token.objects.get_or_create(user=usuario)

        return Response({
            'token': token.key,
            'usuario': UsuarioReadSerializer(usuario).data,
        }, status=status.HTTP_201_CREATED)


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        request.user.auth_token.delete()
        return Response({'message': 'Sesion cerrada correctamente.'}, status=status.HTTP_200_OK)


class MeView(generics.RetrieveUpdateAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = UsuarioReadSerializer

    def get_object(self):
        return self.request.user


class ContactoView(generics.CreateAPIView):
    queryset = MensajeContacto.objects.all()
    serializer_class = ContactoSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):
        serializer.save(id_usuario=self.request.user)


class PerfilView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        perfil = PerfilUsuario.objects.filter(id_usuario=request.user).first()
        if perfil is None:
            return Response({'detail': 'Todavia no completaste tu perfil.'}, status=status.HTTP_404_NOT_FOUND)

        requiere_revision, mensaje = obtener_revision_requerida(perfil)
        return Response({
            'perfil': PerfilUsuarioSerializer(perfil).data,
            'requiere_revision': requiere_revision,
            'mensaje': mensaje,
        })

    def put(self, request):
        import traceback
        try:
            perfil = PerfilUsuario.objects.filter(id_usuario=request.user).first()
            serializer = PerfilUsuarioSerializer(instance=perfil, data=request.data)
            serializer.is_valid(raise_exception=True)
            perfil = serializer.save(id_usuario=request.user)

            HistorialPeso.objects.update_or_create(
                id_usuario=request.user,
                fecha=timezone.localdate(),
                defaults={'peso': perfil.peso_actual}
            )

            asignacion, mensaje = actualizar_rutina_usuario(perfil)
            plan_alimenticio, mensaje_plan = actualizar_plan_alimenticio_usuario(perfil)

            return Response({
                'perfil': PerfilUsuarioSerializer(perfil).data,
                'requiere_revision': asignacion is None,
                'mensaje': mensaje or 'Perfil guardado y rutina recomendada correctamente.',
                'rutina': (
                    UsuarioRutinaReadSerializer(asignacion, context={'request': request}).data
                    if asignacion
                    else None
                ),
                'plan_alimenticio': (
                    UsuarioPlanDetalleReadSerializer(plan_alimenticio, context={'request': request}).data
                    if plan_alimenticio
                    else None
                ),
                'mensaje_plan_alimenticio': mensaje_plan,
            })
        except Exception as e:
            with open("C:/Users/pabli/Desktop/2do Año TSDWAD 2026/Programador-Web-TSDWAD-C2025/back/error.log", "a") as f:
                f.write(traceback.format_exc() + "\n")
            raise


class MiRutinaView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        perfil = PerfilUsuario.objects.filter(id_usuario=request.user).first()
        if perfil is None:
            return Response({'detail': 'Completa tu perfil para obtener una rutina.'}, status=status.HTTP_404_NOT_FOUND)

        asignacion, mensaje = actualizar_rutina_usuario(perfil)
        return Response({
            'requiere_revision': asignacion is None,
            'mensaje': mensaje,
            'asignacion': (
                UsuarioRutinaReadSerializer(asignacion, context={'request': request}).data
                if asignacion
                else None
            ),
        })


class CompletarEjercicioView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        ejercicio_id = request.data.get('ejercicio_id')
        asignacion = UsuarioRutina.objects.filter(id_usuario=request.user).first()

        if asignacion is None:
            return Response({'detail': 'Todavia no tenes una rutina asignada.'}, status=status.HTTP_404_NOT_FOUND)

        ejercicio = Ejercicio.objects.filter(
            id_ejercicio=ejercicio_id,
            id_rutina=asignacion.id_rutina,
        ).first()
        if ejercicio is None:
            return Response({'detail': 'El ejercicio no pertenece a tu rutina.'}, status=status.HTTP_400_BAD_REQUEST)

        registro = RegistroEjercicio.objects.filter(
            id_usuario=request.user,
            id_ejercicio=ejercicio,
            fecha=timezone.localdate(),
        ).first()
        if registro:
            registro.delete()
            completado = False
        else:
            RegistroEjercicio.objects.create(id_usuario=request.user, id_ejercicio=ejercicio)
            completado = True

        return Response({
            'ejercicio_id': ejercicio.id_ejercicio,
            'completado_hoy': completado,
        })


class MiPlanAlimenticioView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        perfil = PerfilUsuario.objects.filter(id_usuario=request.user).first()
        if perfil is None:
            return Response(
                {'detail': 'Completa tu perfil para obtener una orientacion alimenticia.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        asignacion, mensaje = actualizar_plan_alimenticio_usuario(perfil)
        return Response({
            'requiere_revision': asignacion is None,
            'mensaje': mensaje,
            'asignacion': (
                UsuarioPlanDetalleReadSerializer(asignacion, context={'request': request}).data
                if asignacion
                else None
            ),
        })


class CompletarComidaPlanView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        comida_plan_id = request.data.get('plan_comida_id')
        asignacion = UsuarioPlan.objects.filter(
            id_usuario=request.user,
            estado='activo',
        ).select_related('id_plan').order_by('-origen').first()

        if asignacion is None:
            return Response(
                {'detail': 'Todavia no tenes un plan alimenticio asignado.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        comida_plan = PlanComida.objects.filter(
            id_plan_comida=comida_plan_id,
            id_plan=asignacion.id_plan,
        ).first()
        if comida_plan is None:
            return Response(
                {'detail': 'La comida no pertenece a tu plan alimenticio.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        registro = RegistroComidaPlan.objects.filter(
            id_usuario=request.user,
            id_plan_comida=comida_plan,
            fecha=timezone.localdate(),
        ).first()
        if registro:
            registro.delete()
            completada = False
        else:
            RegistroComidaPlan.objects.create(
                id_usuario=request.user,
                id_plan_comida=comida_plan,
            )
            completada = True

        return Response({
            'plan_comida_id': comida_plan.id_plan_comida,
            'completada_hoy': completada,
        })


class RolViewSet(viewsets.ModelViewSet):
    queryset = Rol.objects.order_by('id_rol')
    serializer_class = RolSerializer

    def get_permissions(self):
        if self.action in ['list', 'retrieve']:
            return [AllowAny()]

        return [IsAdminRole()]


class UsuarioViewSet(viewsets.ModelViewSet):
    queryset = Usuario.objects.select_related('id_rol').order_by('id_usuario')
    serializer_class = UsuarioSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['id_rol__nombre_rol', 'is_active']
    search_fields = ['nombre', 'apellido', 'email']
    ordering_fields = ['id_usuario', 'nombre', 'apellido', 'fecha_registro', 'is_active']
    ordering = ['id_usuario']

    def get_serializer_class(self):
        if self.action in ['list', 'retrieve']:
            return UsuarioReadSerializer

        return UsuarioSerializer

    def get_permissions(self):
        if self.action == 'test':
            return [AllowAny()]
        if self.action in ['create', 'crear_nutricionista', 'nutricionistas']:
            return [IsAdminRole()]
        if self.action in ['list', 'destroy']:
            return [IsAdminRole()]
        if self.action in ['retrieve', 'update', 'partial_update']:
            return [IsAuthenticated(), IsSelfOrAdminRole()]

        return [IsAuthenticated()]

    def destroy(self, request, *args, **kwargs):
        usuario_objetivo = self.get_object()
        rol_objetivo = usuario_objetivo.id_rol
        nombre_rol = (rol_objetivo.nombre_rol or '').strip().lower() if rol_objetivo else ''

        es_admin_objetivo = (
            usuario_objetivo.is_superuser
            or usuario_objetivo.id_rol_id == 1
            or nombre_rol in ('administrador', 'admin', 'administrator')
        )

        if es_admin_objetivo:
            return Response(
                {'detail': 'No está permitido eliminar una cuenta con rol de administrador.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        return super().destroy(request, *args, **kwargs)

    @action(detail=False, methods=['get'])
    def me(self, request):
        serializer = UsuarioReadSerializer(request.user)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def nutricionistas(self, request):
        nutricionistas = self.get_queryset().filter(id_rol__nombre_rol='nutricionista')
        serializer = UsuarioReadSerializer(nutricionistas, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['post'], url_path='crear-nutricionista')
    def crear_nutricionista(self, request):
        serializer = NutricionistaCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        nutricionista = serializer.save()
        return Response(UsuarioReadSerializer(nutricionista).data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['get'])
    def test(self, request):
        try:
            with connection.cursor() as cursor:
                cursor.execute('SELECT 1')
            return Response({
                'status': 'success',
                'message': 'Conexion con la base de datos MySQL exitosa',
                'info': 'NutriApp - Backend API',
            }, status=status.HTTP_200_OK)
        except Exception as e:
            return Response({'status': 'error', 'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class PlanViewSet(viewsets.ModelViewSet):
    queryset = Plan.objects.order_by('id_plan')
    serializer_class = PlanSerializer
    permission_classes = [IsAuthenticatedReadOrStaffRoleWrite]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['objetivo', 'nivel_actividad', 'activo']
    search_fields = ['nombre_plan', 'descripcion', 'observaciones']
    ordering_fields = ['id_plan', 'nombre_plan', 'duracion_dias', 'calorias_objetivo', 'objetivo', 'nivel_actividad', 'activo']
    ordering = ['id_plan']

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return PlanDetalleReadSerializer

        return PlanSerializer

    def get_queryset(self):
        queryset = super().get_queryset()

        if user_has_role(self.request.user, 'administrador', 'nutricionista'):
            return queryset

        return queryset.filter(activo=True)


class ComidaViewSet(viewsets.ModelViewSet):
    queryset = Comida.objects.order_by('id_comida')
    serializer_class = ComidaSerializer
    permission_classes = [IsAuthenticatedReadOrStaffRoleWrite]
    pagination_class = None
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ['nombre']
    ordering_fields = ['id_comida', 'nombre', 'calorias']
    ordering = ['id_comida']


class HistorialPesoViewSet(viewsets.ModelViewSet):
    queryset = HistorialPeso.objects.order_by('fecha')
    serializer_class = HistorialPesoSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return self.queryset.filter(id_usuario=self.request.user)

    def perform_create(self, serializer):
        serializer.save(id_usuario=self.request.user)


class UsuarioPlanViewSet(viewsets.ModelViewSet):
    queryset = UsuarioPlan.objects.select_related('id_usuario', 'id_plan').order_by('id_usuario_plan')
    serializer_class = UsuarioPlanSerializer
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ['estado']
    ordering_fields = ['id_usuario_plan', 'fecha_inicio', 'fecha_fin', 'estado']
    ordering = ['id_usuario_plan']

    def get_queryset(self):
        queryset = super().get_queryset()

        if user_has_role(self.request.user, 'administrador', 'nutricionista'):
            return queryset

        return queryset.filter(id_usuario=self.request.user)

    def get_serializer_class(self):
        if self.action in ['list', 'retrieve']:
            return UsuarioPlanReadSerializer

        return UsuarioPlanSerializer

    def get_permissions(self):
        if self.action in ['create', 'update', 'partial_update', 'destroy']:
            return [IsAdminOrNutritionistRole()]

        return [IsAuthenticated()]

    @action(detail=False, methods=['get'], url_path='por-usuario/(?P<usuario_id>[^/.]+)')
    def por_usuario(self, request, usuario_id=None):
        if not user_has_role(request.user, 'administrador', 'nutricionista'):
            usuario_id = request.user.id_usuario

        planes = self.get_queryset().filter(id_usuario=usuario_id)
        serializer = UsuarioPlanReadSerializer(planes, many=True)
        return Response(serializer.data)


class PlanComidaViewSet(viewsets.ModelViewSet):
    queryset = PlanComida.objects.select_related('id_plan', 'id_comida').order_by('id_plan_comida')
    serializer_class = PlanComidaSerializer
    permission_classes = [IsAuthenticatedReadOrStaffRoleWrite]
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ['tipo_comida']
    ordering_fields = ['id_plan_comida', 'tipo_comida']
    ordering = ['id_plan_comida']

    def get_serializer_class(self):
        if self.action in ['list', 'retrieve']:
            return PlanComidaReadSerializer

        return PlanComidaSerializer

    @action(detail=False, methods=['get'], url_path='por-plan/(?P<plan_id>[^/.]+)')
    def por_plan(self, request, plan_id=None):
        comidas = self.queryset.filter(id_plan=plan_id)
        serializer = PlanComidaReadSerializer(comidas, many=True, context={'request': request})
        return Response(serializer.data)


class PerfilesRevisionView(APIView):
    permission_classes = [IsAdminOrNutritionistRole]

    def get(self, request):
        perfiles = (
            PerfilUsuario.objects
            .select_related('id_usuario', 'id_usuario__id_rol')
            .order_by('-fecha_actualizacion')
        )

        planes_prof_por_usuario = {
            up.id_usuario_id: up
            for up in UsuarioPlan.objects.filter(
                estado='activo',
                origen='profesional',
            ).select_related('id_plan')
        }

        rutinas_por_usuario = {
            ur.id_usuario_id: ur
            for ur in UsuarioRutina.objects.select_related('id_rutina')
            if es_rutina_profesional(ur)
        }

        items = []
        for perfil in perfiles:
            req_rutina, msg_rutina = obtener_revision_requerida(perfil)
            req_plan, msg_plan = obtener_revision_alimentaria_requerida(perfil)

            if not req_rutina and not req_plan:
                continue

            usuario = perfil.id_usuario
            plan_prof = planes_prof_por_usuario.get(usuario.id_usuario)
            rutina_prof = rutinas_por_usuario.get(usuario.id_usuario)

            pendiente = (req_plan and plan_prof is None) or (req_rutina and rutina_prof is None)

            items.append({
                'id_usuario': usuario.id_usuario,
                'nombre_completo': f'{usuario.nombre} {usuario.apellido}'.strip(),
                'email': usuario.email,
                'edad': perfil.edad,
                'sexo': perfil.get_sexo_display(),
                'peso_actual': str(perfil.peso_actual),
                'peso_objetivo': str(perfil.peso_objetivo),
                'altura_cm': perfil.altura_cm,
                'objetivo': perfil.get_objetivo_display(),
                'actividad': perfil.get_actividad_display(),
                'preferencia': perfil.get_preferencia_display(),
                'dias_entrenamiento': perfil.dias_entrenamiento,
                'limitaciones': perfil.limitaciones or '',
                'consideraciones_alimentarias': perfil.consideraciones_alimentarias or '',
                'requiere_revision_rutina': req_rutina,
                'mensaje_revision_rutina': msg_rutina,
                'requiere_revision_plan': req_plan,
                'mensaje_revision_plan': msg_plan,
                'plan_asignado_id': plan_prof.id_plan_id if plan_prof else None,
                'plan_asignado_nombre': plan_prof.id_plan.nombre_plan if plan_prof else None,
                'rutina_asignada_id': rutina_prof.id_rutina_id if rutina_prof else None,
                'rutina_asignada_nombre': rutina_prof.id_rutina.nombre if rutina_prof else None,
                'pendiente': pendiente,
            })

        # Pendientes primero, ya revisados despues
        items.sort(key=lambda x: not x['pendiente'])

        planes = [
            {
                'id_plan': p.id_plan,
                'nombre_plan': p.nombre_plan,
                'calorias_objetivo': str(p.calorias_objetivo),
                'duracion_dias': p.duracion_dias,
            }
            for p in Plan.objects.filter(activo=True).order_by('nombre_plan')
        ]

        rutinas = [
            {
                'id_rutina': r.id_rutina,
                'nombre': r.nombre,
                'nivel': r.get_nivel_display(),
                'dias_por_semana': r.dias_por_semana,
            }
            for r in Rutina.objects.filter(activa=True).order_by('nombre')
        ]

        return Response({
            'perfiles': items,
            'planes': planes,
            'rutinas': rutinas,
        }, status=status.HTTP_200_OK)


class AsignarRevisionProfesionalView(APIView):
    permission_classes = [IsAdminOrNutritionistRole]

    def post(self, request, usuario_id):
        usuario = Usuario.objects.filter(id_usuario=usuario_id).first()
        if usuario is None:
            return Response(
                {'detail': 'Usuario no encontrado.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        id_plan = request.data.get('id_plan')
        id_rutina = request.data.get('id_rutina')
        nota = (request.data.get('motivo') or '').strip()

        if not id_plan and not id_rutina:
            return Response(
                {'detail': 'Seleccioná al menos un plan alimenticio o una rutina para asignar.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        nombre_prof = f'{request.user.nombre} {request.user.apellido}'.strip()
        motivo_base = (
            f'Asignación profesional: {nota}'
            if nota
            else f'Asignación profesional realizada por {nombre_prof}.'
        )[:255]

        if id_plan:
            plan = Plan.objects.filter(id_plan=id_plan, activo=True).first()
            if plan is None:
                return Response(
                    {'detail': 'El plan seleccionado no existe o no está activo.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            UsuarioPlan.objects.filter(
                id_usuario=usuario,
                estado='activo',
            ).update(estado='inactivo')

            fecha_inicio = timezone.localdate()
            duracion = max(int(plan.duracion_dias or 1), 1)
            fecha_fin = fecha_inicio + timedelta(days=duracion - 1)

            UsuarioPlan.objects.create(
                id_usuario=usuario,
                id_plan=plan,
                fecha_inicio=fecha_inicio,
                fecha_fin=fecha_fin,
                estado='activo',
                origen='profesional',
                motivo=motivo_base,
            )

        if id_rutina:
            rutina = Rutina.objects.filter(id_rutina=id_rutina, activa=True).first()
            if rutina is None:
                return Response(
                    {'detail': 'La rutina seleccionada no existe o no está activa.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            UsuarioRutina.objects.update_or_create(
                id_usuario=usuario,
                defaults={
                    'id_rutina': rutina,
                    'motivo': motivo_base,
                },
            )

        return Response(
            {'detail': 'Asignación profesional guardada correctamente.'},
            status=status.HTTP_200_OK,
        )

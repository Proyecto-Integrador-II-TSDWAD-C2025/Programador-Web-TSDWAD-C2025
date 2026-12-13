from .models import Rutina, UsuarioRutina

PREFIJO_RUTINA_PROFESIONAL = 'asignación profesional'
PREFIJO_RUTINA_PROFESIONAL_SIN_TILDE = 'asignacion profesional'


def es_rutina_profesional(asignacion):
    if asignacion is None or not asignacion.motivo:
        return False
    motivo = asignacion.motivo.strip().lower()
    return (
        motivo.startswith(PREFIJO_RUTINA_PROFESIONAL)
        or motivo.startswith(PREFIJO_RUTINA_PROFESIONAL_SIN_TILDE)
    )


def obtener_revision_requerida(perfil):
    if perfil.edad < 18:
        return True, 'La rutina debe ser revisada por un profesional porque el perfil corresponde a una persona menor de edad.'

    if perfil.limitaciones.strip():
        return True, 'La rutina debe ser revisada por un profesional porque indicaste una limitacion fisica o consideracion de salud.'

    return False, ''


def obtener_codigo_rutina(perfil):
    nivel_inicial = perfil.actividad == 'bajo' or perfil.dias_entrenamiento < 3

    if perfil.objetivo == 'bajar_grasa':
        return 'descenso_gradual' if nivel_inicial else 'descenso_activo'

    if perfil.objetivo == 'aumentar_masa':
        return 'fuerza_inicial' if nivel_inicial else 'fuerza_intermedia'

    if perfil.objetivo == 'mantener_peso':
        return 'inicio_suave' if nivel_inicial else 'bienestar_general'

    return 'inicio_suave' if nivel_inicial else 'bienestar_general'


def actualizar_rutina_usuario(perfil):
    asignacion_existente = UsuarioRutina.objects.filter(
        id_usuario=perfil.id_usuario
    ).select_related('id_rutina').first()
    if es_rutina_profesional(asignacion_existente):
        return asignacion_existente, ''

    requiere_revision, mensaje = obtener_revision_requerida(perfil)

    if requiere_revision:
        UsuarioRutina.objects.filter(id_usuario=perfil.id_usuario).delete()
        return None, mensaje

    rutina = Rutina.objects.filter(codigo=obtener_codigo_rutina(perfil), activa=True).first()
    if rutina is None:
        return None, 'Todavia no hay una rutina de entrenamiento compatible con tu perfil.'

    motivo = (
        f'Seleccion automatica segun objetivo {perfil.get_objetivo_display().lower()}, '
        f'nivel de actividad {perfil.get_actividad_display().lower()} y '
        f'{perfil.dias_entrenamiento} dias disponibles por semana.'
    )
    if asignacion_existente is None:
        asignacion_existente = UsuarioRutina.objects.create(
            id_usuario=perfil.id_usuario,
            id_rutina=rutina,
            motivo=motivo,
        )
    elif asignacion_existente.id_rutina_id != rutina.id_rutina or asignacion_existente.motivo != motivo:
        asignacion_existente.id_rutina = rutina
        asignacion_existente.motivo = motivo
        asignacion_existente.save()

    return asignacion_existente, ''

# Lista de comprobación de seguridad multiusuario

Estado: **implementación inicial en la rama deploy/multiuser-foundation; no desplegar públicamente hasta completar las pruebas pendientes.**

## Implementado en esta rama
- [x] Registro individual y login/logout.
- [x] Contraseñas derivadas con scrypt y sal aleatoria.
- [x] Sesiones aleatorias en memoria y cookies HttpOnly, SameSite=Lax.
- [x] Código de invitación obligatorio después de crear la primera cuenta.
- [x] Identificador propietario `owner_id` en los proyectos nuevos.
- [x] Comprobación de propietario en rutas de API de proyectos y rutas de medios.
- [x] Listado de proyectos filtrado por usuario.
- [x] Perfiles editoriales separados por usuario.
- [x] Volúmenes persistentes separados para proyectos, cuentas y perfiles.

## Pendiente antes de producción
- [ ] Pruebas automatizadas de registro, login, caducidad y logout.
- [ ] Pruebas de aislamiento con dos cuentas: listar, leer, editar, borrar y descargar proyectos cruzados.
- [ ] Rate limiting para login y registro.
- [ ] Revisar protección CSRF, cabeceras y configuración del proxy HTTPS.
- [ ] Añadir recuperación segura de contraseña y gestión de invitaciones.
- [ ] Límites de cuota, tamaño y concurrencia por usuario.
- [ ] Copias de seguridad y restauración probadas de los tres volúmenes.
- [ ] Migración manual y segura de proyectos antiguos sin propietario (actualmente quedan ocultos).
- [ ] Auditoría final y prueba de carga antes de abrir 80/443 al exterior.

Las sesiones actuales se invalidan al reiniciar el proceso del servidor. No guardar el archivo `.env` ni el código de invitación en GitHub.
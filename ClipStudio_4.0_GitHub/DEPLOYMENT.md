# Despliegue de ClipStudio 4.0 (base multiusuario)

> **IMPORTANTE: la autenticación individual y el aislamiento inicial ya están implementados en esta rama, pero todavía no se ha completado una auditoría ni las pruebas automáticas de acceso cruzado.** No publiques el servicio ni abras los puertos 80/443 hasta completar todos los puntos pendientes de `MULTIUSER_SECURITY_CHECKLIST.md`.

## Cuentas individuales

La pantalla de acceso permite iniciar sesión y crear cuentas. La primera cuenta registrada se crea como cuenta inicial sin código. Para las siguientes cuentas, configura `CLIP_REGISTRATION_CODE` en el archivo `.env` y comparte ese código solo con los miembros del equipo. Usa un código aleatorio largo (24 caracteres o más). Las contraseñas requieren al menos 12 caracteres y se almacenan con scrypt; las sesiones usan cookies HttpOnly y SameSite=Lax. Las sesiones se invalidan al reiniciar el servidor.

Cuando se configura `DATABASE_URL`, las cuentas se guardan en PostgreSQL (Neon) y sobreviven a reinicios y despliegues de Render. Sin esa variable, el desarrollo local sigue usando `auth_data/users.json`. Las sesiones permanecen en memoria y se invalidan al reiniciar el servidor. Los vídeos y trabajos temporales pueden desaparecer al reiniciar Render; descárgalos antes de que la instancia se duerma o reinicie. Las preferencias editoriales y los archivos de trabajo siguen siendo locales. Los proyectos nuevos incluyen el identificador de su propietario. Los proyectos anteriores sin propietario quedan ocultos y no se asignan automáticamente a ninguna cuenta. Haz una copia de seguridad de los tres volúmenes.

## Cookies de YouTube (opcional)

Si YouTube muestra «Sign in to confirm you're not a bot», el administrador puede proporcionar una exportación de cookies de una cuenta que tenga permiso para ver el vídeo. No pegues cookies en GitHub, en el código ni en los registros: son credenciales de sesión.

- Opción recomendada: configura el secreto de entorno `CLIP_YOUTUBE_COOKIES` con el contenido Netscape de un archivo de cookies exportado. La aplicación lo escribe temporalmente con permisos privados y lo elimina al terminar la descarga.
- Alternativa: monta el archivo de cookies en el contenedor y configura `CLIP_YOUTUBE_COOKIES_FILE` con su ruta absoluta.
- Si no se configura ninguna de las dos variables, yt-dlp funciona como antes, sin cookies.

Las cookies caducan y YouTube puede seguir aplicando verificaciones o límites. Usa solo cookies de una cuenta propia o autorizada; no compartas ni reutilices la sesión de otra persona. Al cambiar o revocar la sesión, actualiza o elimina el secreto en el alojamiento.

## Qué incluye esta rama

- Imagen Docker basada en Python 3.11 con FFmpeg y librerías del sistema.
- Docker Compose con almacenamiento persistente para `jobs/`.
- Caddy preparado como proxy HTTPS.
- Variables de entorno de ejemplo.
- El servidor puede escuchar dentro del contenedor en `0.0.0.0`, sin abrir
  directamente el puerto de la aplicación a Internet.

## Requisitos del servidor

- Linux x86_64 recomendado para la primera validación.
- Docker Engine y Docker Compose plugin.
- CPU y RAM suficientes para Whisper y procesamiento de vídeo.
- Disco persistente: los vídeos originales y los resultados pueden ocupar mucho.
- Para un despliegue público, un hostname DNS que apunte al servidor y acceso
  entrante a los puertos 80 y 443.

No se garantiza que una instancia gratuita tenga recursos suficientes ni que
esté disponible en la región elegida. El procesamiento de vídeo puede ser lento
en CPU. La compatibilidad ARM debe probarse antes de elegir una VM ARM.

## Arranque de prueba (solo en el servidor)

1. Crea una base de datos PostgreSQL gratuita en Neon y copia su cadena de conexión. En Render, añade `DATABASE_URL` con esa cadena (incluye SSL, usando `sslmode=require` si Neon lo indica) y `CLIP_REGISTRATION_CODE` con un secreto aleatorio largo. No guardes la cadena de conexión en GitHub ni en el repositorio.
2. Construye la imagen:

   ```bash
   docker compose build
   ```

3. Inicia solo el motor, sin proxy público:

   ```bash
   docker compose up -d app
   docker compose logs -f app
   ```

4. Abre un túnel SSH desde tu ordenador para acceder de forma privada al servidor:

   ```bash
   ssh -L 8765:127.0.0.1:8765 usuario@IP_DEL_SERVIDOR
   ```

5. En tu navegador abre `http://127.0.0.1:8765` y crea la primera cuenta. Mantén el túnel SSH abierto. Después configura el código de invitación en `.env` y reinicia el servicio. Comparte ese código solo con los miembros.

El puerto publicado está ligado a `127.0.0.1`; no es accesible directamente desde Internet. No publiques el puerto ni crees un túnel público en esta fase.

El volumen Docker `clipping_jobs` conserva los proyectos aunque se recree el
contenedor. Haz copias de seguridad periódicas de ese volumen.

## Dominio gratuito (cuando la seguridad esté lista)

Como no hay dominio propio, una posibilidad es crear un subdominio gratuito con
DuckDNS y apuntarlo a la IP pública del servidor. Después se configurará ese
nombre en `.env` y Caddy podrá solicitar un certificado HTTPS automáticamente,
siempre que los puertos 80 y 443 sean accesibles desde Internet.

Un nombre DuckDNS no es un servidor ni proporciona alojamiento. Cloudflare
Tunnel con hostname propio requiere gestionar un dominio en Cloudflare; los
Quick Tunnels son temporales y no deben usarse como URL estable de producción.

## Trabajo obligatorio antes de abrir el acceso

1. Añadir rate limiting al login y al registro.
2. Completar pruebas automáticas con dos cuentas para todos los endpoints y las rutas de medios.
3. Añadir cuotas de almacenamiento y límites de trabajos simultáneos por usuario.
4. Probar copias de seguridad y restauración de los tres volúmenes.
5. Definir recuperación de contraseña y gestión de invitaciones.
6. Revisar cookies, CSRF, cabeceras y logs detrás del proxy HTTPS.
7. Decidir cómo migrar los proyectos antiguos sin propietario; por seguridad permanecen ocultos.
8. Hacer una auditoría final y una prueba de carga.

Hasta completar y probar todos estos puntos, el proxy queda limitado a
localhost y no debe cambiarse a una interfaz pública.

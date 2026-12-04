# Despliegue de ClipStudio 4.0 (base multiusuario)

> **IMPORTANTE: esta rama todavía NO está lista para exponer públicamente.**
> La versión actual no tiene cuentas de usuario, autorización por proyecto ni
> separación de archivos. Los endpoints de la API permiten acceder a proyectos
> por su identificador. No publiques el servicio ni abras los puertos 80/443
> hasta completar la fase de seguridad descrita abajo.

## Cuentas individuales\n\nLa pantalla de acceso permite iniciar sesión y crear cuentas. La primera cuenta registrada se crea como cuenta inicial sin código. Para las siguientes cuentas, configura `CLIP_REGISTRATION_CODE` en el archivo `.env` y comparte ese código solo con los miembros del equipo. Usa un código aleatorio largo (24 caracteres o más). Las contraseñas requieren al menos 12 caracteres y se almacenan con scrypt; las sesiones usan cookies HttpOnly y SameSite=Lax. Las sesiones se invalidan al reiniciar el servidor.\n\nLos usuarios se guardan en el volumen persistente `clipping_auth`; los proyectos nuevos incluyen el identificador de su propietario. Los proyectos anteriores sin propietario quedan ocultos y no se asignan automáticamente a ninguna cuenta. Haz una copia de seguridad de ambos volúmenes.\n\n## Qué incluye esta rama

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

1. Copia `.env.example` a `.env`, cambia `CLIP_REGISTRATION_CODE` por un secreto aleatorio y configura los demás valores.
2. Construye la imagen:

   ```bash
   docker compose build
   ```

3. Inicia solo el motor, sin proxy público:

   ```bash
   docker compose up -d app
   docker compose logs -f app
   ```

4. Comprueba desde el propio servidor que responde en el puerto interno. No
   publiques el puerto ni crees un túnel público en esta fase.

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

1. Crear registro y login individual con contraseñas almacenadas mediante hash
   seguro (Argon2id o bcrypt), sesiones seguras y protección CSRF.
2. Añadir `user_id` a cada proyecto y migrar de forma controlada los proyectos
   existentes.
3. Filtrar `/api/jobs`, todas las rutas `/api/jobs/<id>/...`, `/media/...`,
   subida, borrado, reanudación, edición y descarga por propietario del proyecto.
4. Proteger también los ficheros originales y cualquier endpoint que devuelva
   datos o resultados.
5. Evitar que los identificadores de proyecto sean el único control de acceso.
6. Añadir límites de tamaño, cuota por usuario, límites de concurrencia y
   protección contra abuso de subida y procesamiento.
7. Revisar cookies (HttpOnly, Secure, SameSite), cabeceras, logs y recuperación
   de contraseña. No guardar secretos en Git.
8. Probar con dos cuentas: una no debe poder listar, leer, modificar, borrar ni
   descargar proyectos de la otra.

Hasta completar y probar todos estos puntos, el proxy queda limitado a
localhost y no debe cambiarse a una interfaz pública.

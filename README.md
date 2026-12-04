# ClipStudio 4.0

Aplicación web local para crear clips verticales destinados a YouTube Shorts, Instagram Reels y TikTok. Utiliza Python, FFmpeg y Whisper. No requiere una API de IA de pago.

## Funciones

- Importación de vídeos locales o enlaces de YouTube autorizados y directos finalizados.
- Selección automática de momentos relevantes y editor manual con intervalos exactos.
- Subtítulos automáticos, revisión de español, censura escrita configurable y edición manual.
- Títulos, hashtags temáticos y consulta de tendencias de Google; hashtags de redes introducidos manualmente.
- Encuadre vertical y composición streamer + gameplay, con detección facial o ajuste manual.
- Edición dinámica, zoom y fundidos; exportación MP4 con AMD AMF si está disponible.
- Cancelación, reanudación, borrado de proyectos y guardado de borradores.
- Recomendaciones adaptadas mediante un ranking de preferencias locales.

## Instalación en Windows

1. Instala Python 3.11 de 64 bits y FFmpeg. Para FFmpeg puedes usar `winget install --id Gyan.FFmpeg -e` en PowerShell.
2. Clona el repositorio o descarga el código y descomprímelo.
3. Ejecuta `INSTALAR_WINDOWS.bat`. Instala las dependencias, incluido OpenCV, y abre el servidor local.
4. Abre http://127.0.0.1:8765 si el navegador no se abre automáticamente.
5. En las siguientes sesiones ejecuta `ABRIR_WINDOWS.bat`. Mantén abierta la consola mientras se procesa un vídeo.

## Actualización desde una versión anterior

Con el servidor cerrado, copia los archivos de código sobre tu instalación anterior. Conserva `.venv`, `jobs`, `models` y `editor_preferences.json`. Si faltan dependencias, ejecuta `INSTALAR_MEJORAS_3_3.bat`.

## Datos y limitaciones

Los proyectos, vídeos, modelos descargados y preferencias permanecen en el equipo y están excluidos por `.gitignore`. Usa solo material que tengas permiso para reutilizar. El aprendizaje es un ranking local, no una red neuronal entrenada con métricas de redes. El motor acelerado puede recurrir a CPU. La vista previa del editor no reproduce todos los efectos finales. Consulta `README_ACTUALIZACION.txt` para más detalles. La integración completa con YouTube y AMD en Windows no está verificada en este entorno.

La aplicación está diseñada para ejecutarse localmente; publicar el código en GitHub no aloja el motor de vídeo.


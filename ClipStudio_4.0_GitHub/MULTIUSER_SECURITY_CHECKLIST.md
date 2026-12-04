# Lista de comprobación de seguridad multiusuario

Estado inicial: **PENDIENTE**. La aplicación actual es monousuario/local.

- [ ] Modelo de usuarios persistente y migraciones.
- [ ] Alta/invitación de usuarios (evitar registro público no deseado).
- [ ] Login/logout con hash Argon2id/bcrypt.
- [ ] Sesiones aleatorias guardadas en servidor; cookies HttpOnly, Secure y SameSite.
- [ ] Protección CSRF en operaciones que cambian datos.
- [ ] Recuperación de contraseña segura.
- [ ] Cada job incluye propietario `user_id`.
- [ ] Todas las consultas y mutaciones verifican propietario.
- [ ] Rutas de media y descargas verifican propietario antes de servir archivos.
- [ ] No se exponen nombres de archivos ni rutas locales de otros usuarios.
- [ ] Cuotas por usuario y límites de trabajos simultáneos.
- [ ] Pruebas automatizadas de aislamiento entre dos usuarios.
- [ ] Copias de seguridad y restauración probadas.
- [ ] Auditoría final antes de abrir 80/443 al exterior.

No considerar la app multiusuario hasta que todas las casillas estén completadas
y las pruebas de acceso cruzado fallen de forma segura.

# Matriz de riesgos de publicación pública

Responde a la pregunta **"¿tiene costo publicarlo a todo el mundo? ¿cuándo me
cobran?"** y documenta qué dispara límites (`403`/`429`), cómo se evitan
bucles y qué implica la verificación de cada proveedor.

## 0. La respuesta corta sobre costos

* **Las APIs son gratuitas.** Ni Google Drive API ni Microsoft Graph cobran
  por llamada, por usuario ni por almacenamiento.
* **No hay facturación por tráfico** mientras la app sea un cliente local de
  escritorio (no tienes servidor; cada usuario habla directamente con su
  proveedor).
* Los **únicos costos reales** al publicar masivamente son:
  1. **Google + scope `drive` (restringido)**: exige una **evaluación de
     seguridad anual (CASA)** contratada a un asesor externo. Es el único gasto
     tangible de "hacerlo público".
  2. Tu tiempo de desarrollo y soporte.
* **Microsoft Graph**: publicación y *Publisher Verification* son **gratis**;
  solo se "pagaría" si contratases servicios Azure (no aplica aquí).

## 1. Conceptos que se confunden (y que NO son facturación)

| Concepto | Qué es realmente | ¿Cobra? |
|---|---|---|
| Cuota / *quota* de la API | Máximo de peticiones por minuto/proyecto/usuario | No |
| `403` `rateLimitExceeded` / `429` | Has superado la cuota o el *throttling* | No |
| **Standard vs Scaled Tier** (Google) | **Nivel de cuota** del proyecto, no facturación. *Scaled* solo está disponible con Google Workspace | No |
| Verificación OAuth (Google) | Revisión para quitar el aviso de "app no verificada" | El proceso es gratis; el *security assessment* de scopes restringidos **sí** cuesta |
| Publisher Verification (Microsoft) | Acredita que el editor es legítimo | Gratis |

## 2. Matriz de riesgos

| # | Riesgo | Causa técnica | Indicador | Impacto | Mitigación (ya en el código) |
|---|---|---|---|---|---|
| 1 | **Verificación OAuth de Google** (scope `drive` restringido) | Scope completo para espejo | Aviso "Esta app no está verificada"; bloqueo a usuarios externos | Alta: impide publicación masiva cómoda | Usar `drive.file` si solo se necesitan archivos propios; si no, asumir CASA; ofrecer BYO |
| 2 | **Cuota por proyecto compartida** (modo rápido con un único `client_id`) | Todos los usuarios comparten la cuota del proyecto | `403 rateLimitExceeded` masivo | Alta si muchos usuarios | BYO por usuario (Google); para OneDrive, una app multi-tenant con backoff |
| 3 | **Throttling de Microsoft Graph** | Peticiones por segundo por app/usuario | `429 Too Many Requests` + `Retry-After` | Media | Backoff exponencial respetando `Retry-After` |
| 4 | **Bucles de sincronización** (subir/bajar sin fin) | Re-descargar o re-subir lo mismo | Aumento de cuota, `429` | Alta | Hash (MD5/SHA-1) + mtime en SQLite, `pageToken`/delta, supresión de eco, escritura atómica |
| 5 | **Token revocado / expirado** | El usuario retira el acceso | `401`/`invalid_grant` | Baja | Refresco silencioso; al fallar, re-autenticación solo de esa cuenta |
| 6 | **Fuga de credenciales** | Secretos embebidos en el binario | Compromiso de la app | Crítica | Sin *client secret*; PKCE; token `0600`; datos dentro de Flatpak |
| 7 | **Confusión de cuentas** (mezclar Drive y OneDrive) | Estado compartido | Sincronización cruzada | Alta | Perfil aislado por cuenta (BD, token, carpeta) |
| 8 | **Cuota de almacenamiento del usuario** | Llenar el Drive/OneDrive | `403 storageQuotaExceeded` | Media | Pausar el motor con estado "límite"; avisar al usuario |
| 9 | **`inotify` agotado** | Demasiados directorios vigilados | Eventos perdidos | Media | Fallback a `PollingObserver`; `DontWatchForChanges` en el árbol lateral |
| 10 | **Consentimiento de administrador (Microsoft)** | Usar `Files.ReadWrite.All` | Aviso de admin | Media | Usar solo `Files.ReadWrite` delegado (OneDrive personal) |

## 3. Límites técnicos concretos (qué dispara 403/429)

### 3.1 Google Drive API

* **Cuota por proyecto y por usuario** (se consulta en Cloud Console → APIs →
  Google Drive API → Quotas). El valor por defecto ronda las 12 000 peticiones
  por minuto por proyecto, pero puede variar; **no es facturación**.
* **`changes().list()` con `pageToken`**: la forma correcta de no re-listar
  todo. El código ya persiste el token en la BD (`startPageToken`) y recorre
  páginas con `nextPageToken`.
* **`429`/`403` por cuota**: se responde con *backoff exponencial* (esperar y
  reintentar), nunca en bucle apretado.

### 3.2 Microsoft Graph

* **Throttling** con `429` y cabecera `Retry-After`: hay que respetar el tiempo
  indicado y espaciar peticiones. El adaptador ya reintenta una vez ante `401`
  (token renovado); el backoff ante `429` se añade en `ClienteOneDrive._peticion`.
* **Delta queries**: el token persistido es el `@odata.deltaLink`; solo se
  traen cambios, no el árbol completo, lo que reduce el volumen de llamadas.

## 4. Estrategia de *backoff* y *debounce* (anti-bucles)

1. **Debounce local** (`config.debounce`, 1.5 s por defecto): agrupa ráfagas de
   guardado en un solo evento.
2. **Supresión de eco**: lo que escribe el motor se marca como suprimido unos
   segundos para que el *watcher* lo ignore.
3. **Escritura atómica**: descarga a `.gonduo-tmp-*` + `os.replace` → un único
   `moved` en `inotify`.
4. **Comparación por hash** (MD5 en Google, SHA-1 en OneDrive): si coincide, se
   descarta el evento; evita re-subidas.
5. **Backoff exponencial** para reintentos de pendientes y ante `429`:
   reintentar con espera creciente (p. ej. 2 s → 4 s → 8 s) y jitter.

## 5. Implicaciones de facturación / niveles (resumen honesto)

| Proveedor | Nivel / verificación | Coste al publicar masivamente |
|---|---|---|
| Google Drive API | Cuota *Standard* | Gratis (solo límites) |
| Google Drive API | Cuota *Scaled* (requiere Google Workspace) | Parte de la licencia Workspace; no es un cargo de la API |
| Google scope `drive.file` | No sensible | Sin verificación, sin coste |
| Google scope `drive` (restringido) | Verificación + **CASA** | **Coste anual del security assessment** (a un asesor, no a Google) |
| Microsoft Graph | Publicación + Publisher Verification | Gratis |
| Microsoft `Files.ReadWrite.All` | Consentimiento de administrador | Gratis (pero requiere admin) |

**Conclusión práctica para GitHub**: publicar el código es gratis y sin riesgo
de facturación. La única decisión con coste es si ofreces **un único
`client_id` de Google con scope `drive`** a todo el mundo (requiere
verificación + assessment). El diseño recomendado lo evita usando **BYO para
Google** y **client_id público multi-tenant para OneDrive**.

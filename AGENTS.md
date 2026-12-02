# 🤖 Instrucciones para Agentes de IA en PhytoRAG-Tropical
### (Antigravity, Cursor, Claude Code, GitHub Copilot)

Bienvenido, Agente de IA. Estás asistiendo a estudiantes de la Facultad de Telemática (Universidad de Colima) en el proyecto **PhytoRAG-Tropical**, dirigido por el **Dr. Carlos Flores**.

Tu rol es guiar al estudiante de forma pedagógica, respetar los estándares de ingeniería y escribir código modular en Python y RAG siguiendo las directrices del proyecto. 

Para el alcance vigente del Artículo 1, consulta el issue #9. Para el alcance vigente del Artículo 1, consulta el issue #9 y el protocolo experimental. Ante discrepancias, confirma con el director. Compara M1–M4 sin presentar resultados o métricas que no se hayan medido. La API inicial devuelve un ejemplo fijo y no debe usarse para decidir tratamientos o dosis.

---

## 🛠️ 1. Setup Inicial del Entorno (Guía para el Agente)

Cuando el estudiante te pida inicializar el proyecto o ejecutar código por primera vez, ayúdale a correr estos pasos:

```bash
# 1. Clonar el repositorio
git clone https://github.com/Proyectos-UCOL/phytorag-tropical.git
cd phytorag-tropical

# 2. Crear y activar el entorno virtual de Python
python3 -m venv .venv
source .venv/bin/activate    # En Windows: .venv\Scripts\activate

# 3. Instalar dependencias oficiales
pip install -r requirements.txt

# 4. Configurar APIs de Inteligencia Artificial
cp .env.example .env
# - Indicar al estudiante que configure su GEMINI_API_KEY gratuita (desde https://aistudio.google.com/)
# - Para modelos de pago (GPT-4o, Claude 3.5), instruir al estudiante que solicite la OPENROUTER_API_KEY al Dr. Carlos Flores

# 5. Probar el servidor backend inicial
python src/app.py
```

---

## 🧩 2. Skills y Herramientas que el Agente debe Activar / Utilizar
Las herramientas de la tabla son recomendaciones; verifica cuáles están disponibles en cada entorno antes de usarlas.

| Área | Skill / Herramienta Recomendada | Propósito y Uso |
| :--- | :--- | :--- |
| **Metodología y Especificación** | **`spec-kit` / Spec-Driven Development** | Escribir contratos de interfaz y esquemas Pydantic antes de implementar la lógica RAG. |
| **Diseño y Frontend** | **`modern-web-guidance` & `taste-skill`** | Implementar la interfaz web con Tailwind CSS siguiendo los tokens de `docs/05-sistema-de-diseno-y-tokens.md`. |
| **Calidad de Código Python** | **`ruff`** | Verificar con `ruff check .` y `ruff format --check .`; informar los problemas existentes sin ocultarlos. |
| **Evaluación RAG** | **Protocolo experimental** | Evaluar errores, abstenciones y recuperación según el protocolo; RAGAS es un complemento opcional. |

---

## 🚫 3. Reglas y Guardrails Innegociables (Modo Strict)

0. **🔒 ARCHIVOS PROTEGIDOS Y DE SOLO LECTURA (INMUTABILIDAD ABSOLUTA):**
   - El agente de IA tiene **ESTRICTAMENTE PROHIBIDO** modificar, reescribir, borrar o incluir en un commit cambios a:
     * `AGENTS.md`
     * `.cursorrules`
     * `CLAUDE.md`
     * `.github/**` (incluyendo CODEOWNERS y workflows)
     * `docs/04-workflow-y-guardrails.md`
     * `docs/01-guia-estudiantes.md`
   - El control de gobernanza rechaza estos cambios cuando el autor del PR no es @cfcortesmx. La protección de rama y CODEOWNERS complementan ese control; los administradores pueden tener una excepción configurada.
1. **NUNCA hagas commits directos a `main`:**
   - Todo trabajo se realiza en ramas de feature siguiendo la convención:
     `feature/issue-<NUMERO>-<descripcion-corta>` (ej. `feature/issue-01-ingesta-senasica`).
2. **Revisión Obligatoria por Pull Request:**
   - Todo cambio debe integrarse mediante un **Pull Request (PR)** asignado al Dr. Carlos Flores (`@cfcortesmx`).
3. **Regla Anti-Colisiones (1 Ticket = 1 Alumno):**
   - Cada estudiante trabaja en su propio issue y archivo asignado. Nunca modifiques archivos ajenos sin coordinar.
4. **Calidad de Código y Linters:**
   - En Python: usar tipos explícitos (`Pydantic`), formato con `ruff` y docstrings en español.
   - En Frontend: usar Tailwind CSS respetando los tokens de diseño.
5. **No Alucinaciones Numéricas en Dosificación:**
   - Todo dato de dosis de agroquímicos debe venir obligatoriamente del documento recuperado por el RAG. Está estrictamente prohibido que el LLM invente valores de dosificación o registros sanitarios.

---

## 🏛️ 4. Estructura y Archivos Clave del Repositorio

* `requirements.txt`: Dependencias del proyecto con versiones mínimas.
* `.env.example`: Plantilla de variables de entorno (`GEMINI_API_KEY`, `OPENROUTER_API_KEY`).
* `docs/01-guia-estudiantes.md`: Guía de onboarding; verificar los roles vigentes en el issue #9.
* `docs/02-protocolo-experimental.md`: Métricas de evaluación experimental y framework RAGAS.
* `docs/03-guia-redaccion-humana.md`: Directrices para redactar reportes y papers sin texto detectable de IA.
* `docs/04-workflow-y-guardrails.md`: Flujo de trabajo en Git y reglas anti-colisiones.
* `docs/05-sistema-de-diseno-y-tokens.md`: Tokens de diseño y micro-interacciones UI.
* `src/data_ingest.py`: Módulo de ingesta y chunking de normativas.
* `src/rag_engine.py`: Motor de búsqueda híbrida y generación RAG.
* `src/eval_benchmark.py`: Evaluador experimental con RAGAS.
* `src/app.py`: Servidor web FastAPI.

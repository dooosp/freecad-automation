import { extname, resolve } from 'node:path';
import { loadShopProfile } from '../config/profile-service.js';
import { loadRuleProfile } from '../config/rule-profile-service.js';
import { runPythonJsonScript } from '../../../lib/context-loader.js';
import { hasFreeCADRuntime } from '../../../lib/paths.js';
import { runScript as runFreeCADScript } from '../../../lib/runner.js';

export const SUPPORTED_BREP_DFM_EXTENSIONS = new Set(['.step', '.stp', '.fcstd']);

export function isBrepDfmModelPath(filePath = '') {
  if (typeof filePath !== 'string' || !filePath.trim()) return false;
  return SUPPORTED_BREP_DFM_EXTENSIONS.has(extname(filePath.trim()).toLowerCase());
}

function resolveExplicitModelPath({ freecadRoot, modelPath, stepPath, configPath, config }) {
  const direct = modelPath || stepPath || (isBrepDfmModelPath(configPath) ? configPath : null);
  if (direct) {
    return freecadRoot ? resolve(freecadRoot, direct) : resolve(direct);
  }
  const fromConfig = config?.file || config?.step_file || config?.model_file;
  if (typeof fromConfig === 'string' && fromConfig.trim()) {
    return freecadRoot ? resolve(freecadRoot, fromConfig) : resolve(fromConfig);
  }
  const importedStep = config?.import?.source_step;
  const hasShapes = Array.isArray(config?.shapes) && config.shapes.length > 0;
  if (!hasShapes && typeof importedStep === 'string' && isBrepDfmModelPath(importedStep)) {
    return freecadRoot ? resolve(freecadRoot, importedStep) : resolve(importedStep);
  }
  return null;
}

export function createDfmService({
  loadShopProfileFn = loadShopProfile,
  loadRuleProfileFn = loadRuleProfile,
  runPythonJsonScriptFn = runPythonJsonScript,
  hasFreeCADRuntimeFn = hasFreeCADRuntime,
} = {}) {
  return async function runDfm({
    freecadRoot,
    runScript = runFreeCADScript,
    loadConfig,
    configPath,
    modelPath = null,
    stepPath = null,
    config,
    process = 'machining',
    profileName = null,
    standard,
    accessAxis = null,
  }) {
    const directCadInput = Boolean(modelPath || stepPath || isBrepDfmModelPath(configPath));
    const loadedConfig = directCadInput
      ? (config ? structuredClone(config) : {})
      : (config ?? await loadConfig(resolve(freecadRoot, configPath)));
    const dfmConfig = structuredClone(loadedConfig);
    const ruleProfile = await loadRuleProfileFn(freecadRoot, loadedConfig, { silent: true });
    const resolvedStandard = loadedConfig.standard || standard || ruleProfile?.standards?.default_standard || 'KS';
    dfmConfig.standard = resolvedStandard;
    dfmConfig.manufacturing = { ...(dfmConfig.manufacturing || {}), process };
    if (accessAxis) {
      dfmConfig.manufacturing.access_axis = accessAxis;
    }
    if (ruleProfile) {
      dfmConfig.rule_profile = ruleProfile;
    }

    const shopProfile = await loadShopProfileFn(freecadRoot, profileName);
    if (shopProfile) {
      dfmConfig.shop_profile = shopProfile;
    }

    const resolvedModelPath = resolveExplicitModelPath({
      freecadRoot,
      modelPath,
      stepPath,
      configPath,
      config: dfmConfig,
    });

    if (resolvedModelPath) {
      if (!hasFreeCADRuntimeFn()) {
        const err = new Error('FreeCAD runtime is unavailable for 3D B-Rep DFM analysis.');
        err.code = 'FREECAD_RUNTIME_UNAVAILABLE';
        throw err;
      }
      const brepPayload = {
        ...dfmConfig,
        file: resolvedModelPath,
      };
      // Explicit CAD/STEP input must never fall back to TOML estimation on failure.
      return runScript('brep_dfm.py', brepPayload, { timeout: 120_000 });
    }

    if (Array.isArray(dfmConfig.shapes) && dfmConfig.shapes.some((shape) => shape && Object.hasOwn(shape, 'side_relief_radius_mm'))
        && hasFreeCADRuntimeFn()) {
      try {
        const model = await runScript('create_model.py', { ...dfmConfig, export: null }, { timeout: 60_000 });
        if (model.dfm?.success) return model.dfm;
      } catch {
        // The metadata path still reports the declared relief as unverified.
      }
    }

    if (freecadRoot) {
      return runPythonJsonScriptFn(freecadRoot, 'scripts/dfm_checker.py', dfmConfig, { timeout: 60_000 });
    }

    return runScript('dfm_checker.py', dfmConfig, { timeout: 60_000 });
  };
}

export const runDfm = createDfmService();

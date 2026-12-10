export interface WorkspaceDetailPanelsState {
  aiObservabilityExpanded: boolean;
  comparisonJsonExpanded: boolean;
}

export const DEFAULT_WORKSPACE_DETAIL_PANELS_STATE: Readonly<WorkspaceDetailPanelsState> = {
  aiObservabilityExpanded: false,
  comparisonJsonExpanded: false,
};

export function createInitialWorkspacePanelsState(): WorkspaceDetailPanelsState {
  return {
    aiObservabilityExpanded: false,
    comparisonJsonExpanded: false,
  };
}

export function toggleAiObservabilityPanel(
  state: WorkspaceDetailPanelsState
): WorkspaceDetailPanelsState {
  return {
    ...state,
    aiObservabilityExpanded: !state.aiObservabilityExpanded,
  };
}

export function toggleComparisonJsonPanel(
  state: WorkspaceDetailPanelsState
): WorkspaceDetailPanelsState {
  return {
    ...state,
    comparisonJsonExpanded: !state.comparisonJsonExpanded,
  };
}

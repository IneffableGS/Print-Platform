export type RoadmapCategory = 'feature' | 'ui' | 'engine' | 'infra' | 'fix';

export type RoadmapStatus = 'done' | 'in_progress' | 'planned';

export interface RoadmapEntry {
  id: string;
  entryDate: string; // YYYY-MM-DD
  title: string;
  summary: string;
  category: RoadmapCategory;
  status: RoadmapStatus;
  module: string;
  highlights: string[];
  affectedPaths: string[];
  author: string;
  createdAt?: string | null;
  updatedAt?: string | null;
}

export interface RoadmapEntryDraft {
  entryDate: string;
  title: string;
  summary: string;
  category: RoadmapCategory;
  status: RoadmapStatus;
  module: string;
  highlights: string[];
  affectedPaths: string[];
  author?: string;
}

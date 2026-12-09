'use client';

import { useCallback, useEffect, useMemo, useImperativeHandle, forwardRef, useRef, useState } from 'react';
import { useParams } from 'next/navigation';
import axios from 'axios';
import { toast } from 'sonner';
import SegmentedSelector from '../SegmentedSelector';
import { useTranslations } from '@/i18n/use-translations';
import type { TranslateFn } from '@/i18n/types';
import { useLabelingHeaderQuery, useLabelingStructureQueryByType } from '@/modules/labelings/manage/labelingManagerQueries';
import { useSaveLabelingStructureMutation } from '@/modules/labelings/manage/labelingManagerMutations';
import { getApiErrorMessage } from '@/lib/getApiErrorMessage';
import { AdminFormBuilder, normalizeAdminSections, sanitizeAdminSectionsForSave } from '@/components/context-question';
import type { LabelingStructureSection } from '@/modules/labelings/labelingsTypes';
import { useInvitationAssignmentOptionsQuery } from '@/modules/user/userQueries';
import { useAutoSave, type SaveReason } from '@/lib/hooks/useAutoSave';

type FormTabProps = {
  labelingId: number;
  hasBackgroundForm: boolean;
  isFormOnly: boolean; //either has or not csv file

};

type FormType = 'main' | 'background';

export type FormTabHandle = {
  save: () => void;
  isSaving: boolean;
};

function findUntitledSectionIndex(sections: LabelingStructureSection[]): number {
  return sections.findIndex((section) => (section.title ?? '').trim() === '');
}

function getSaveErrorMessage(error: unknown, t: TranslateFn): string {
  if (axios.isAxiosError(error) && error.response?.data?.code === 'INVALID_FORM_STRUCTURE') {
    const sectionErrors: unknown = error.response.data.errors?.sections;
    if (Array.isArray(sectionErrors)) {
      const untitledIndex = sectionErrors.findIndex((sectionError) => sectionError?.title);
      if (untitledIndex !== -1) {
        return t('labelings.create.errors.sectionTitleRequired', { index: untitledIndex + 1 });
      }
    }
    return t('labelings.create.errors.invalidFormStructure');
  }
  return getApiErrorMessage(error, t('labelings.create.errors.saveStructure'));
}

const FormTab = forwardRef<FormTabHandle, FormTabProps>(({ labelingId, hasBackgroundForm, isFormOnly }, ref) => {
  const { t } = useTranslations();
  const [activeFormType, setActiveFormType] = useState<FormType>('main');
  const [sections, setSections] = useState<LabelingStructureSection[]>([]);

  const structureQuery = useLabelingStructureQueryByType(labelingId, activeFormType);
  const saveMutation = useSaveLabelingStructureMutation();

  const allowContext = activeFormType === 'main' && !isFormOnly; //if is only a form, allowContext won't be "allowed" //therefore, we wont have "AddContext" button
  const loadedSnapshotRef = useRef<string | null>(null);
  const sectionsRef = useRef(sections);

  const {
    save: saveStructure,
    markChanged,
    hasChanges: hasUnsavedChanges,
  } = useAutoSave({
    save: async () => {
      const payload = sanitizeAdminSectionsForSave(sectionsRef.current);
      await saveMutation.mutateAsync({ id: labelingId, sections: payload, formType: activeFormType });
    },
    canSave: (reason: SaveReason) => {
      if (Number.isNaN(labelingId)) {
        toast.error(t('labelings.create.errors.invalidId'));
        return false;
      }
      const untitledIndex = findUntitledSectionIndex(sectionsRef.current);
      if (untitledIndex !== -1) {
        if (reason === 'manual') {
          toast.error(t('labelings.create.errors.sectionTitleRequired', { index: untitledIndex + 1 }));
        }
        return false;
      }
      return true;
    },
    getSuccessMessage: (reason: SaveReason) =>
      reason === 'auto' ? t('labelings.create.success.formAutoSaved') : t('labelings.create.success.formSaved'),
    getErrorMessage: (error: unknown) => getSaveErrorMessage(error, t),
  });

  useEffect(() => {
    if (!hasBackgroundForm && activeFormType === 'background') {
      setActiveFormType('main');
    }
  }, [activeFormType, hasBackgroundForm]);

  useEffect(() => {
    sectionsRef.current = sections;
  }, [sections]);

  useEffect(() => {
    if (!structureQuery.data?.structure) {
      return;
    }

    const snapshotKey = `${activeFormType}:${structureQuery.dataUpdatedAt}`;
    if (loadedSnapshotRef.current === snapshotKey || hasUnsavedChanges()) {
      return;
    }

    setSections(normalizeAdminSections(structureQuery.data.structure, { allowContext, t }));
    loadedSnapshotRef.current = snapshotKey;
  }, [activeFormType, allowContext, hasUnsavedChanges, structureQuery.data?.structure, structureQuery.dataUpdatedAt, t]);

  const columns = structureQuery.data?.columns ?? [];

  const handleSaveStructure = useCallback(() => saveStructure('manual'), [saveStructure]);

  const handleSectionsChange = useCallback((nextSections: LabelingStructureSection[]) => {
    markChanged();
    setSections(nextSections);
  }, [markChanged]);

  const handleFormTypeChange = useCallback(
    async (nextFormType: FormType) => {
      if (nextFormType === activeFormType) {
        return;
      }

      if (hasUnsavedChanges()) {
        const untitledIndex = findUntitledSectionIndex(sectionsRef.current);
        if (untitledIndex !== -1) {
          toast.error(t('labelings.create.errors.sectionTitleRequired', { index: untitledIndex + 1 }));
          return;
        }

        const didSave = await saveStructure('auto');
        if (!didSave) {
          return;
        }
      }

      setActiveFormType(nextFormType);
    },
    [activeFormType, hasUnsavedChanges, saveStructure, t]
  );

  useEffect(() => {
    const handleSaveEvent = (event: Event) => {
      const customEvent = event as CustomEvent<{ tab?: string }>;
      if (customEvent.detail?.tab === 'form') {
        void handleSaveStructure();
      }
    };

    window.addEventListener('labelings-manage:save', handleSaveEvent);
    return () => {
      window.removeEventListener('labelings-manage:save', handleSaveEvent);
    };
  }, [handleSaveStructure]);

  useImperativeHandle(
    ref,
    () => ({
      save: () => {
        void handleSaveStructure();
      },
      isSaving: saveMutation.isPending,
    }),
    [handleSaveStructure, saveMutation.isPending]
  );

  useEffect(() => {
    if (structureQuery.error) {
      toast.error(getApiErrorMessage(structureQuery.error, t('labelings.create.errors.loadData')));
    }
  }, [structureQuery.error, t]);


  return (
  <div className="relative min-h-full w-full">
    <div className="mx-auto w-[80%]">
      {hasBackgroundForm ? (
        <div className="mx-auto mt-2">
          <SegmentedSelector
            value={activeFormType}
            onChange={(nextFormType) => void handleFormTypeChange(nextFormType)}
            ariaLabel={t('labelings.create.formType.ariaLabel')}
            options={[
              {
                value: 'main',
                label: t('labelings.create.formType.mainLabel'),
                tooltip: t('labelings.create.formType.mainTooltip'),
              },
              {
                value: 'background',
                label: t('labelings.create.formType.backgroundLabel'),
                tooltip: t('labelings.create.formType.backgroundTooltip'),
              },
            ]}
          />
        </div>
      ) : null}

      <div className="mt-2 space-y-6">
        <AdminFormBuilder
          sections={sections}
          columns={columns}
          allowContext={allowContext}
          onChange={handleSectionsChange}
        />
      </div>
    </div>

  </div>
  )});

FormTab.displayName = 'FormTab';
export { FormTab };

export default function FormPage() {
  const params = useParams<{ labeling_id: string }>();
  const labelingId = useMemo(() => Number(params?.labeling_id), [params]);
  const headerQuery = useLabelingHeaderQuery(labelingId);

    return(
   <FormTab labelingId={labelingId} hasBackgroundForm={Boolean(headerQuery.data?.labeling?.has_background_form)} 
   isFormOnly={Boolean(headerQuery.data?.labeling?.form_mode)}
    />
  );


}

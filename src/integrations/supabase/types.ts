export type Json =
  | string
  | number
  | boolean
  | null
  | { [key: string]: Json | undefined }
  | Json[]

export type Database = {
  // Allows to automatically instantiate createClient with right options
  // instead of createClient<Database, { PostgrestVersion: 'XX' }>(URL, KEY)
  __InternalSupabase: {
    PostgrestVersion: "14.18"
  }
  public: {
    Tables: {
      ai_usage_events: {
        Row: {
          completion_tokens: number
          cost_usd_snapshot: number | null
          created_at: string
          duration_ms: number | null
          feature: string
          id: string
          model: string
          params: Json | null
          prompt_preview: string | null
          prompt_tokens: number
          response_preview: string | null
          system_prompt: string | null
          total_tokens: number
          user_id: string
        }
        ComputedFields: never
        Insert: {
          completion_tokens?: number
          cost_usd_snapshot?: number | null
          created_at?: string
          duration_ms?: number | null
          feature: string
          id?: string
          model: string
          params?: Json | null
          prompt_preview?: string | null
          prompt_tokens?: number
          response_preview?: string | null
          system_prompt?: string | null
          total_tokens?: number
          user_id: string
        }
        Update: {
          completion_tokens?: number
          cost_usd_snapshot?: number | null
          created_at?: string
          duration_ms?: number | null
          feature?: string
          id?: string
          model?: string
          params?: Json | null
          prompt_preview?: string | null
          prompt_tokens?: number
          response_preview?: string | null
          system_prompt?: string | null
          total_tokens?: number
          user_id?: string
        }
        Relationships: []
      }
      api_key_usage_events: {
        Row: {
          created_at: string
          id: number
          key_fp: string
          provider: string
          seconds: number
          user_id: string
          words: number
        }
        ComputedFields: never
        Insert: {
          created_at?: string
          id?: number
          key_fp: string
          provider: string
          seconds?: number
          user_id: string
          words?: number
        }
        Update: {
          created_at?: string
          id?: number
          key_fp?: string
          provider?: string
          seconds?: number
          user_id?: string
          words?: number
        }
        Relationships: []
      }
      asr_learned_corrections: {
        Row: {
          category: string
          confidence: number
          corrected: string
          created_at: string
          engine: string
          frequency: number
          id: string
          last_used: string
          note: string | null
          original: string
          profile_id: string
          scope: string
          updated_at: string
          user_id: string
        }
        ComputedFields: never
        Insert: {
          category?: string
          confidence?: number
          corrected: string
          created_at?: string
          engine?: string
          frequency?: number
          id?: string
          last_used?: string
          note?: string | null
          original: string
          profile_id?: string
          scope?: string
          updated_at?: string
          user_id: string
        }
        Update: {
          category?: string
          confidence?: number
          corrected?: string
          created_at?: string
          engine?: string
          frequency?: number
          id?: string
          last_used?: string
          note?: string | null
          original?: string
          profile_id?: string
          scope?: string
          updated_at?: string
          user_id?: string
        }
        Relationships: []
      }
      asr_pending_corrections: {
        Row: {
          ai_reason: string | null
          confidence: number
          correct_text: string
          created_at: string
          engine: string | null
          id: string
          occurrences: number
          resolved_at: string | null
          rule_ids: string[]
          run_id: string | null
          status: string
          user_id: string
          wrong_text: string
        }
        ComputedFields: never
        Insert: {
          ai_reason?: string | null
          confidence?: number
          correct_text: string
          created_at?: string
          engine?: string | null
          id?: string
          occurrences?: number
          resolved_at?: string | null
          rule_ids?: string[]
          run_id?: string | null
          status?: string
          user_id: string
          wrong_text: string
        }
        Update: {
          ai_reason?: string | null
          confidence?: number
          correct_text?: string
          created_at?: string
          engine?: string | null
          id?: string
          occurrences?: number
          resolved_at?: string | null
          rule_ids?: string[]
          run_id?: string | null
          status?: string
          user_id?: string
          wrong_text?: string
        }
        Relationships: [
          {
            foreignKeyName: "asr_pending_corrections_run_id_fkey"
            columns: ["run_id"]
            isOneToOne: false
            referencedRelation: "asr_training_runs"
            referencedColumns: ["id"]
          },
        ]
      }
      asr_pipeline_events: {
        Row: {
          comparison_run_id: string | null
          created_at: string
          details: NonNullable<Json>
          event_type: string
          experiment_id: string
          id: string
          level: string
          message: string
          recording_fingerprint: string | null
          stage: string
          user_id: string
        }
        ComputedFields: never
        Insert: {
          comparison_run_id?: string | null
          created_at?: string
          details?: NonNullable<Json>
          event_type: string
          experiment_id: string
          id?: string
          level?: string
          message: string
          recording_fingerprint?: string | null
          stage: string
          user_id: string
        }
        Update: {
          comparison_run_id?: string | null
          created_at?: string
          details?: NonNullable<Json>
          event_type?: string
          experiment_id?: string
          id?: string
          level?: string
          message?: string
          recording_fingerprint?: string | null
          stage?: string
          user_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "asr_pipeline_events_comparison_run_id_fkey"
            columns: ["comparison_run_id"]
            isOneToOne: false
            referencedRelation: "comparison_runs"
            referencedColumns: ["id"]
          },
        ]
      }
      asr_training_runs: {
        Row: {
          audio_duration_ms: number | null
          audio_filename: string | null
          audio_path: string | null
          audio_size: number | null
          cer_a: number | null
          cer_b: number | null
          corrections_applied: number
          created_at: string
          hyp_a_text: string | null
          hyp_b_text: string | null
          id: string
          learning_mode: string
          model_a: string | null
          model_b: string | null
          notes: string | null
          ref_text: string
          source_kind: string
          source_label: string | null
          source_ref: string | null
          term_recall_a: number | null
          term_recall_b: number | null
          user_id: string
          wer_a: number | null
          wer_b: number | null
        }
        ComputedFields: never
        Insert: {
          audio_duration_ms?: number | null
          audio_filename?: string | null
          audio_path?: string | null
          audio_size?: number | null
          cer_a?: number | null
          cer_b?: number | null
          corrections_applied?: number
          created_at?: string
          hyp_a_text?: string | null
          hyp_b_text?: string | null
          id?: string
          learning_mode?: string
          model_a?: string | null
          model_b?: string | null
          notes?: string | null
          ref_text: string
          source_kind: string
          source_label?: string | null
          source_ref?: string | null
          term_recall_a?: number | null
          term_recall_b?: number | null
          user_id: string
          wer_a?: number | null
          wer_b?: number | null
        }
        Update: {
          audio_duration_ms?: number | null
          audio_filename?: string | null
          audio_path?: string | null
          audio_size?: number | null
          cer_a?: number | null
          cer_b?: number | null
          corrections_applied?: number
          created_at?: string
          hyp_a_text?: string | null
          hyp_b_text?: string | null
          id?: string
          learning_mode?: string
          model_a?: string | null
          model_b?: string | null
          notes?: string | null
          ref_text?: string
          source_kind?: string
          source_label?: string | null
          source_ref?: string | null
          term_recall_a?: number | null
          term_recall_b?: number | null
          user_id?: string
          wer_a?: number | null
          wer_b?: number | null
        }
        Relationships: []
      }
      community_themes: {
        Row: {
          colors: NonNullable<Json>
          created_at: string
          created_by: string | null
          element_overrides: Json | null
          id: string
          name: string
          name_he: string
          slug: string
          style: Json | null
          updated_at: string
        }
        ComputedFields: never
        Insert: {
          colors: NonNullable<Json>
          created_at?: string
          created_by?: string | null
          element_overrides?: Json | null
          id?: string
          name: string
          name_he: string
          slug: string
          style?: Json | null
          updated_at?: string
        }
        Update: {
          colors?: NonNullable<Json>
          created_at?: string
          created_by?: string | null
          element_overrides?: Json | null
          id?: string
          name?: string
          name_he?: string
          slug?: string
          style?: Json | null
          updated_at?: string
        }
        Relationships: []
      }
      comparison_runs: {
        Row: {
          audio_duration_ms: number | null
          cer: number | null
          config_snapshot: NonNullable<Json>
          corrections_count: number | null
          created_at: string
          elapsed_ms: number | null
          engine: string | null
          hotwords_count: number | null
          hypothesis_text: string | null
          id: string
          kind: string
          len_ratio: number | null
          model: string | null
          notes: string | null
          recording_fingerprint: string
          recording_label: string | null
          reference_text: string | null
          source_run_id: string | null
          term_recall: number | null
          updated_at: string
          user_id: string
          user_verdict: string | null
          wer: number | null
        }
        ComputedFields: never
        Insert: {
          audio_duration_ms?: number | null
          cer?: number | null
          config_snapshot?: NonNullable<Json>
          corrections_count?: number | null
          created_at?: string
          elapsed_ms?: number | null
          engine?: string | null
          hotwords_count?: number | null
          hypothesis_text?: string | null
          id?: string
          kind: string
          len_ratio?: number | null
          model?: string | null
          notes?: string | null
          recording_fingerprint: string
          recording_label?: string | null
          reference_text?: string | null
          source_run_id?: string | null
          term_recall?: number | null
          updated_at?: string
          user_id: string
          user_verdict?: string | null
          wer?: number | null
        }
        Update: {
          audio_duration_ms?: number | null
          cer?: number | null
          config_snapshot?: NonNullable<Json>
          corrections_count?: number | null
          created_at?: string
          elapsed_ms?: number | null
          engine?: string | null
          hotwords_count?: number | null
          hypothesis_text?: string | null
          id?: string
          kind?: string
          len_ratio?: number | null
          model?: string | null
          notes?: string | null
          recording_fingerprint?: string
          recording_label?: string | null
          reference_text?: string | null
          source_run_id?: string | null
          term_recall?: number | null
          updated_at?: string
          user_id?: string
          user_verdict?: string | null
          wer?: number | null
        }
        Relationships: []
      }
      conversion_history: {
        Row: {
          created_at: string
          duration_ms: number | null
          file_name: string
          file_path: string | null
          file_size: number | null
          folder: string | null
          id: string
          original_name: string
          output_format: string
          output_size: number | null
          updated_at: string
          user_id: string
        }
        ComputedFields: never
        Insert: {
          created_at?: string
          duration_ms?: number | null
          file_name: string
          file_path?: string | null
          file_size?: number | null
          folder?: string | null
          id?: string
          original_name: string
          output_format?: string
          output_size?: number | null
          updated_at?: string
          user_id: string
        }
        Update: {
          created_at?: string
          duration_ms?: number | null
          file_name?: string
          file_path?: string | null
          file_size?: number | null
          folder?: string | null
          id?: string
          original_name?: string
          output_format?: string
          output_size?: number | null
          updated_at?: string
          user_id?: string
        }
        Relationships: []
      }
      diarization_jobs: {
        Row: {
          created_at: string
          engine: string
          error_message: string | null
          external_job_id: string | null
          file_name: string | null
          file_path: string | null
          id: string
          language: string | null
          progress: number | null
          result: Json | null
          resume_data: Json | null
          speaker_roles: Json | null
          status: string
          updated_at: string
          user_id: string
        }
        ComputedFields: never
        Insert: {
          created_at?: string
          engine?: string
          error_message?: string | null
          external_job_id?: string | null
          file_name?: string | null
          file_path?: string | null
          id?: string
          language?: string | null
          progress?: number | null
          result?: Json | null
          resume_data?: Json | null
          speaker_roles?: Json | null
          status?: string
          updated_at?: string
          user_id: string
        }
        Update: {
          created_at?: string
          engine?: string
          error_message?: string | null
          external_job_id?: string | null
          file_name?: string | null
          file_path?: string | null
          id?: string
          language?: string | null
          progress?: number | null
          result?: Json | null
          resume_data?: Json | null
          speaker_roles?: Json | null
          status?: string
          updated_at?: string
          user_id?: string
        }
        Relationships: []
      }
      diarization_results: {
        Row: {
          created_at: string
          diarization_method: string | null
          duration: number
          engine: string | null
          file_name: string | null
          id: string
          processing_time: number | null
          segments: NonNullable<Json>
          speaker_count: number
          speaker_names: NonNullable<Json>
          speakers: NonNullable<Json>
          transcript_id: string | null
          updated_at: string
          user_id: string
        }
        ComputedFields: never
        Insert: {
          created_at?: string
          diarization_method?: string | null
          duration?: number
          engine?: string | null
          file_name?: string | null
          id?: string
          processing_time?: number | null
          segments?: NonNullable<Json>
          speaker_count?: number
          speaker_names?: NonNullable<Json>
          speakers?: NonNullable<Json>
          transcript_id?: string | null
          updated_at?: string
          user_id: string
        }
        Update: {
          created_at?: string
          diarization_method?: string | null
          duration?: number
          engine?: string | null
          file_name?: string | null
          id?: string
          processing_time?: number | null
          segments?: NonNullable<Json>
          speaker_count?: number
          speaker_names?: NonNullable<Json>
          speakers?: NonNullable<Json>
          transcript_id?: string | null
          updated_at?: string
          user_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "diarization_results_transcript_id_fkey"
            columns: ["transcript_id"]
            isOneToOne: false
            referencedRelation: "transcripts"
            referencedColumns: ["id"]
          },
        ]
      }
      folders: {
        Row: {
          color: string | null
          created_at: string
          drive_folder_id: string | null
          drive_folder_name: string | null
          drive_synced_at: string | null
          emoji: string | null
          id: string
          name: string
          parent_id: string | null
          pinned: boolean
          position: number
          updated_at: string
          user_id: string
        }
        ComputedFields: never
        Insert: {
          color?: string | null
          created_at?: string
          drive_folder_id?: string | null
          drive_folder_name?: string | null
          drive_synced_at?: string | null
          emoji?: string | null
          id?: string
          name: string
          parent_id?: string | null
          pinned?: boolean
          position?: number
          updated_at?: string
          user_id: string
        }
        Update: {
          color?: string | null
          created_at?: string
          drive_folder_id?: string | null
          drive_folder_name?: string | null
          drive_synced_at?: string | null
          emoji?: string | null
          id?: string
          name?: string
          parent_id?: string | null
          pinned?: boolean
          position?: number
          updated_at?: string
          user_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "folders_parent_id_fkey"
            columns: ["parent_id"]
            isOneToOne: false
            referencedRelation: "folders"
            referencedColumns: ["id"]
          },
        ]
      }
      lora_training_jobs: {
        Row: {
          adapter_path: string | null
          base_model: string
          batch_size: number
          cer_after: number | null
          cer_before: number | null
          created_at: string
          ct2_model_path: string | null
          current_epoch: number | null
          current_step: number | null
          dataset_size: number
          epochs: number
          error_message: string | null
          eval_loss: number | null
          finished_at: string | null
          hardware_info: Json | null
          id: string
          job_name: string
          learning_rate: number
          log_tail: string | null
          lora_alpha: number
          lora_dropout: number
          lora_r: number
          progress: number
          started_at: string | null
          status: string
          total_steps: number | null
          train_loss: number | null
          updated_at: string
          user_id: string
          wer_after: number | null
          wer_before: number | null
        }
        ComputedFields: never
        Insert: {
          adapter_path?: string | null
          base_model: string
          batch_size?: number
          cer_after?: number | null
          cer_before?: number | null
          created_at?: string
          ct2_model_path?: string | null
          current_epoch?: number | null
          current_step?: number | null
          dataset_size?: number
          epochs?: number
          error_message?: string | null
          eval_loss?: number | null
          finished_at?: string | null
          hardware_info?: Json | null
          id?: string
          job_name: string
          learning_rate?: number
          log_tail?: string | null
          lora_alpha?: number
          lora_dropout?: number
          lora_r?: number
          progress?: number
          started_at?: string | null
          status?: string
          total_steps?: number | null
          train_loss?: number | null
          updated_at?: string
          user_id: string
          wer_after?: number | null
          wer_before?: number | null
        }
        Update: {
          adapter_path?: string | null
          base_model?: string
          batch_size?: number
          cer_after?: number | null
          cer_before?: number | null
          created_at?: string
          ct2_model_path?: string | null
          current_epoch?: number | null
          current_step?: number | null
          dataset_size?: number
          epochs?: number
          error_message?: string | null
          eval_loss?: number | null
          finished_at?: string | null
          hardware_info?: Json | null
          id?: string
          job_name?: string
          learning_rate?: number
          log_tail?: string | null
          lora_alpha?: number
          lora_dropout?: number
          lora_r?: number
          progress?: number
          started_at?: string | null
          status?: string
          total_steps?: number | null
          train_loss?: number | null
          updated_at?: string
          user_id?: string
          wer_after?: number | null
          wer_before?: number | null
        }
        Relationships: []
      }
      migration_logs: {
        Row: {
          created_at: string
          error_message: string | null
          execution_time_ms: number | null
          file_name: string | null
          id: string
          result: string | null
          sql_content: string
          status: string
          user_id: string | null
        }
        ComputedFields: never
        Insert: {
          created_at?: string
          error_message?: string | null
          execution_time_ms?: number | null
          file_name?: string | null
          id?: string
          result?: string | null
          sql_content: string
          status?: string
          user_id?: string | null
        }
        Update: {
          created_at?: string
          error_message?: string | null
          execution_time_ms?: number | null
          file_name?: string | null
          id?: string
          result?: string | null
          sql_content?: string
          status?: string
          user_id?: string | null
        }
        Relationships: []
      }
      profiles: {
        Row: {
          avatar_url: string | null
          created_at: string
          email: string | null
          full_name: string | null
          id: string
          updated_at: string
        }
        ComputedFields: never
        Insert: {
          avatar_url?: string | null
          created_at?: string
          email?: string | null
          full_name?: string | null
          id: string
          updated_at?: string
        }
        Update: {
          avatar_url?: string | null
          created_at?: string
          email?: string | null
          full_name?: string | null
          id?: string
          updated_at?: string
        }
        Relationships: []
      }
      shared_transcripts: {
        Row: {
          created_at: string | null
          expires_at: string | null
          id: string
          is_active: boolean | null
          share_token: string
          transcript_id: string
          user_id: string
          view_count: number | null
        }
        ComputedFields: never
        Insert: {
          created_at?: string | null
          expires_at?: string | null
          id?: string
          is_active?: boolean | null
          share_token?: string
          transcript_id: string
          user_id: string
          view_count?: number | null
        }
        Update: {
          created_at?: string | null
          expires_at?: string | null
          id?: string
          is_active?: boolean | null
          share_token?: string
          transcript_id?: string
          user_id?: string
          view_count?: number | null
        }
        Relationships: [
          {
            foreignKeyName: "shared_transcripts_transcript_id_fkey"
            columns: ["transcript_id"]
            isOneToOne: false
            referencedRelation: "transcripts"
            referencedColumns: ["id"]
          },
        ]
      }
      system_secrets: {
        Row: {
          created_at: string | null
          key: string
          value: string
        }
        ComputedFields: never
        Insert: {
          created_at?: string | null
          key: string
          value: string
        }
        Update: {
          created_at?: string | null
          key?: string
          value?: string
        }
        Relationships: []
      }
      text_analysis_cache: {
        Row: {
          created_at: string
          duplicates: NonNullable<Json>
          id: string
          results: NonNullable<Json>
          text_hash: string
          updated_at: string
          user_id: string
          word_count: number
        }
        ComputedFields: never
        Insert: {
          created_at?: string
          duplicates?: NonNullable<Json>
          id?: string
          results?: NonNullable<Json>
          text_hash: string
          updated_at?: string
          user_id: string
          word_count?: number
        }
        Update: {
          created_at?: string
          duplicates?: NonNullable<Json>
          id?: string
          results?: NonNullable<Json>
          text_hash?: string
          updated_at?: string
          user_id?: string
          word_count?: number
        }
        Relationships: []
      }
      torah_lexicon_terms: {
        Row: {
          approval_status: string
          canonical_term: string
          category: string
          confidence: number
          context_tags: string[]
          created_at: string
          id: string
          normalized_term: string
          notes: string | null
          pronunciation: string | null
          source: string
          updated_at: string
          usage_count: number
          user_id: string
          variants: string[]
        }
        ComputedFields: never
        Insert: {
          approval_status?: string
          canonical_term: string
          category?: string
          confidence?: number
          context_tags?: string[]
          created_at?: string
          id?: string
          normalized_term: string
          notes?: string | null
          pronunciation?: string | null
          source?: string
          updated_at?: string
          usage_count?: number
          user_id: string
          variants?: string[]
        }
        Update: {
          approval_status?: string
          canonical_term?: string
          category?: string
          confidence?: number
          context_tags?: string[]
          created_at?: string
          id?: string
          normalized_term?: string
          notes?: string | null
          pronunciation?: string | null
          source?: string
          updated_at?: string
          usage_count?: number
          user_id?: string
          variants?: string[]
        }
        Relationships: []
      }
      transcript_versions: {
        Row: {
          action_label: string | null
          ai_usage_event_id: string | null
          audio_file_path: string | null
          created_at: string
          detected_language: string | null
          engine_label: string | null
          folder_id: string | null
          id: string
          source: string
          text: string
          transcript_id: string
          transcription_job_id: string | null
          user_id: string
          version_number: number
          word_count: number | null
          word_timings: Json | null
        }
        ComputedFields: never
        Insert: {
          action_label?: string | null
          ai_usage_event_id?: string | null
          audio_file_path?: string | null
          created_at?: string
          detected_language?: string | null
          engine_label?: string | null
          folder_id?: string | null
          id?: string
          source?: string
          text: string
          transcript_id: string
          transcription_job_id?: string | null
          user_id: string
          version_number?: number
          word_count?: never
          word_timings?: Json | null
        }
        Update: {
          action_label?: string | null
          ai_usage_event_id?: string | null
          audio_file_path?: string | null
          created_at?: string
          detected_language?: string | null
          engine_label?: string | null
          folder_id?: string | null
          id?: string
          source?: string
          text?: string
          transcript_id?: string
          transcription_job_id?: string | null
          user_id?: string
          version_number?: number
          word_count?: never
          word_timings?: Json | null
        }
        Relationships: [
          {
            foreignKeyName: "transcript_versions_ai_usage_event_id_fkey"
            columns: ["ai_usage_event_id"]
            isOneToOne: false
            referencedRelation: "ai_usage_events"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "transcript_versions_folder_id_fkey"
            columns: ["folder_id"]
            isOneToOne: false
            referencedRelation: "folders"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "transcript_versions_transcript_id_fkey"
            columns: ["transcript_id"]
            isOneToOne: false
            referencedRelation: "transcripts"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "transcript_versions_transcription_job_id_fkey"
            columns: ["transcription_job_id"]
            isOneToOne: false
            referencedRelation: "transcription_jobs"
            referencedColumns: ["id"]
          },
        ]
      }
      transcription_jobs: {
        Row: {
          completed_chunks: number | null
          created_at: string
          engine: string
          error_message: string | null
          file_name: string | null
          file_path: string | null
          id: string
          language: string | null
          partial_result: string | null
          progress: number | null
          result_text: string | null
          status: string
          total_chunks: number | null
          updated_at: string
          user_id: string
        }
        ComputedFields: never
        Insert: {
          completed_chunks?: number | null
          created_at?: string
          engine?: string
          error_message?: string | null
          file_name?: string | null
          file_path?: string | null
          id?: string
          language?: string | null
          partial_result?: string | null
          progress?: number | null
          result_text?: string | null
          status?: string
          total_chunks?: number | null
          updated_at?: string
          user_id: string
        }
        Update: {
          completed_chunks?: number | null
          created_at?: string
          engine?: string
          error_message?: string | null
          file_name?: string | null
          file_path?: string | null
          id?: string
          language?: string | null
          partial_result?: string | null
          progress?: number | null
          result_text?: string | null
          status?: string
          total_chunks?: number | null
          updated_at?: string
          user_id?: string
        }
        Relationships: []
      }
      transcripts: {
        Row: {
          audio_file_path: string | null
          category: string | null
          created_at: string
          edited_text: string | null
          engine: string
          folder: string | null
          folder_id: string | null
          id: string
          is_favorite: boolean | null
          notes: string | null
          tags: string[] | null
          text: string
          title: string | null
          updated_at: string
          user_id: string
          word_timings: Json | null
        }
        ComputedFields: never
        Insert: {
          audio_file_path?: string | null
          category?: string | null
          created_at?: string
          edited_text?: string | null
          engine?: string
          folder?: string | null
          folder_id?: string | null
          id?: string
          is_favorite?: boolean | null
          notes?: string | null
          tags?: string[] | null
          text: string
          title?: string | null
          updated_at?: string
          user_id: string
          word_timings?: Json | null
        }
        Update: {
          audio_file_path?: string | null
          category?: string | null
          created_at?: string
          edited_text?: string | null
          engine?: string
          folder?: string | null
          folder_id?: string | null
          id?: string
          is_favorite?: boolean | null
          notes?: string | null
          tags?: string[] | null
          text?: string
          title?: string | null
          updated_at?: string
          user_id?: string
          word_timings?: Json | null
        }
        Relationships: [
          {
            foreignKeyName: "transcripts_folder_id_fkey"
            columns: ["folder_id"]
            isOneToOne: false
            referencedRelation: "folders"
            referencedColumns: ["id"]
          },
        ]
      }
      user_api_keys: {
        Row: {
          assemblyai_key: string | null
          assemblyai_keys_pool: Json | null
          claude_key: string | null
          created_at: string
          deepgram_key: string | null
          deepgram_keys_pool: Json | null
          gemini_key: string | null
          google_key: string | null
          google_keys_pool: Json | null
          groq_key: string | null
          groq_keys_pool: Json | null
          huggingface_key: string | null
          id: string
          ollama_base_url: string | null
          openai_key: string | null
          openai_keys_pool: Json | null
          updated_at: string
          user_identifier: string
          whisper_api_key: string | null
          whisper_server_url: string | null
        }
        ComputedFields: never
        Insert: {
          assemblyai_key?: string | null
          assemblyai_keys_pool?: Json | null
          claude_key?: string | null
          created_at?: string
          deepgram_key?: string | null
          deepgram_keys_pool?: Json | null
          gemini_key?: string | null
          google_key?: string | null
          google_keys_pool?: Json | null
          groq_key?: string | null
          groq_keys_pool?: Json | null
          huggingface_key?: string | null
          id?: string
          ollama_base_url?: string | null
          openai_key?: string | null
          openai_keys_pool?: Json | null
          updated_at?: string
          user_identifier: string
          whisper_api_key?: string | null
          whisper_server_url?: string | null
        }
        Update: {
          assemblyai_key?: string | null
          assemblyai_keys_pool?: Json | null
          claude_key?: string | null
          created_at?: string
          deepgram_key?: string | null
          deepgram_keys_pool?: Json | null
          gemini_key?: string | null
          google_key?: string | null
          google_keys_pool?: Json | null
          groq_key?: string | null
          groq_keys_pool?: Json | null
          huggingface_key?: string | null
          id?: string
          ollama_base_url?: string | null
          openai_key?: string | null
          openai_keys_pool?: Json | null
          updated_at?: string
          user_identifier?: string
          whisper_api_key?: string | null
          whisper_server_url?: string | null
        }
        Relationships: []
      }
      user_preferences: {
        Row: {
          active_pronunciation_profile: string
          compare_settings_json: Json | null
          created_at: string
          cuda_beam_size: number | null
          cuda_cloud_save: string | null
          cuda_compute_type: string | null
          cuda_fast_mode: boolean | null
          cuda_hotwords: string | null
          cuda_no_condition_prev: boolean | null
          cuda_paragraph_threshold: number | null
          cuda_preload_mode: string | null
          cuda_preset: string | null
          cuda_vad_aggressive: boolean | null
          custom_themes: Json | null
          dashboard_view_mode: string | null
          default_ai_model: string | null
          design_overrides: Json | null
          diarize_enabled: boolean
          draft_text: string | null
          editor_columns: number | null
          engine: string | null
          folder_sort_asc: boolean | null
          folder_sort_key: string | null
          folder_view_mode: string | null
          font_family: string | null
          font_size: number | null
          id: string
          line_height: number | null
          live_chunk_sec: number | null
          live_mic_gain: number | null
          loshon_kodesh_enabled: boolean
          personal_pronunciation_enabled: boolean
          player_layout: string | null
          pronunciation_layout_mode: string
          sidebar_pinned: boolean | null
          source_language: string | null
          tab_settings_json: Json | null
          text_color: string | null
          theme: string | null
          updated_at: string
          user_id: string
        }
        ComputedFields: never
        Insert: {
          active_pronunciation_profile?: string
          compare_settings_json?: Json | null
          created_at?: string
          cuda_beam_size?: number | null
          cuda_cloud_save?: string | null
          cuda_compute_type?: string | null
          cuda_fast_mode?: boolean | null
          cuda_hotwords?: string | null
          cuda_no_condition_prev?: boolean | null
          cuda_paragraph_threshold?: number | null
          cuda_preload_mode?: string | null
          cuda_preset?: string | null
          cuda_vad_aggressive?: boolean | null
          custom_themes?: Json | null
          dashboard_view_mode?: string | null
          default_ai_model?: string | null
          design_overrides?: Json | null
          diarize_enabled?: boolean
          draft_text?: string | null
          editor_columns?: number | null
          engine?: string | null
          folder_sort_asc?: boolean | null
          folder_sort_key?: string | null
          folder_view_mode?: string | null
          font_family?: string | null
          font_size?: number | null
          id?: string
          line_height?: number | null
          live_chunk_sec?: number | null
          live_mic_gain?: number | null
          loshon_kodesh_enabled?: boolean
          personal_pronunciation_enabled?: boolean
          player_layout?: string | null
          pronunciation_layout_mode?: string
          sidebar_pinned?: boolean | null
          source_language?: string | null
          tab_settings_json?: Json | null
          text_color?: string | null
          theme?: string | null
          updated_at?: string
          user_id: string
        }
        Update: {
          active_pronunciation_profile?: string
          compare_settings_json?: Json | null
          created_at?: string
          cuda_beam_size?: number | null
          cuda_cloud_save?: string | null
          cuda_compute_type?: string | null
          cuda_fast_mode?: boolean | null
          cuda_hotwords?: string | null
          cuda_no_condition_prev?: boolean | null
          cuda_paragraph_threshold?: number | null
          cuda_preload_mode?: string | null
          cuda_preset?: string | null
          cuda_vad_aggressive?: boolean | null
          custom_themes?: Json | null
          dashboard_view_mode?: string | null
          default_ai_model?: string | null
          design_overrides?: Json | null
          diarize_enabled?: boolean
          draft_text?: string | null
          editor_columns?: number | null
          engine?: string | null
          folder_sort_asc?: boolean | null
          folder_sort_key?: string | null
          folder_view_mode?: string | null
          font_family?: string | null
          font_size?: number | null
          id?: string
          line_height?: number | null
          live_chunk_sec?: number | null
          live_mic_gain?: number | null
          loshon_kodesh_enabled?: boolean
          personal_pronunciation_enabled?: boolean
          player_layout?: string | null
          pronunciation_layout_mode?: string
          sidebar_pinned?: boolean | null
          source_language?: string | null
          tab_settings_json?: Json | null
          text_color?: string | null
          theme?: string | null
          updated_at?: string
          user_id?: string
        }
        Relationships: []
      }
      user_prompts: {
        Row: {
          category: string
          created_at: string
          id: string
          label: string
          prompt: string
          updated_at: string
          user_id: string
        }
        ComputedFields: never
        Insert: {
          category?: string
          created_at?: string
          id?: string
          label: string
          prompt: string
          updated_at?: string
          user_id: string
        }
        Update: {
          category?: string
          created_at?: string
          id?: string
          label?: string
          prompt?: string
          updated_at?: string
          user_id?: string
        }
        Relationships: []
      }
      user_roles: {
        Row: {
          id: string
          role: Database["public"]["Enums"]["app_role"]
          user_id: string
        }
        ComputedFields: never
        Insert: {
          id?: string
          role: Database["public"]["Enums"]["app_role"]
          user_id: string
        }
        Update: {
          id?: string
          role?: Database["public"]["Enums"]["app_role"]
          user_id?: string
        }
        Relationships: []
      }
      youtube_jobs: {
        Row: {
          backend: string | null
          completed_at: string | null
          created_at: string
          current_stage: string | null
          duration_sec: number | null
          error: string | null
          id: string
          job_kind: string
          last_error: string | null
          mode: string
          output_files: NonNullable<Json>
          overall_percent: number
          progress_pct: number
          resume_token: Json | null
          stages: NonNullable<Json>
          status: string
          thumbnail_url: string | null
          title: string | null
          transcript_id: string | null
          updated_at: string
          url: string
          user_id: string
          video_title: string | null
        }
        ComputedFields: never
        Insert: {
          backend?: string | null
          completed_at?: string | null
          created_at?: string
          current_stage?: string | null
          duration_sec?: number | null
          error?: string | null
          id?: string
          job_kind?: string
          last_error?: string | null
          mode?: string
          output_files?: NonNullable<Json>
          overall_percent?: number
          progress_pct?: number
          resume_token?: Json | null
          stages?: NonNullable<Json>
          status?: string
          thumbnail_url?: string | null
          title?: string | null
          transcript_id?: string | null
          updated_at?: string
          url: string
          user_id: string
          video_title?: string | null
        }
        Update: {
          backend?: string | null
          completed_at?: string | null
          created_at?: string
          current_stage?: string | null
          duration_sec?: number | null
          error?: string | null
          id?: string
          job_kind?: string
          last_error?: string | null
          mode?: string
          output_files?: NonNullable<Json>
          overall_percent?: number
          progress_pct?: number
          resume_token?: Json | null
          stages?: NonNullable<Json>
          status?: string
          thumbnail_url?: string | null
          title?: string | null
          transcript_id?: string | null
          updated_at?: string
          url?: string
          user_id?: string
          video_title?: string | null
        }
        Relationships: []
      }
    }
    Views: {
      [_ in never]: never
    }
    Functions: {
      deploy_edge_fn: {
        Args: { p_slug: string; p_source_code: string }
        Returns: Json
      }
      edit_transcript_proxy: {
        Args: {
          p_action: string
          p_custom_prompt?: string
          p_model?: string
          p_target_language?: string
          p_text: string
          p_tone_style?: string
        }
        Returns: Json
      }
      exec_sql: { Args: { query: string }; Returns: Json }
      exec_sql_return: { Args: { query: string }; Returns: Json }
      execute_sql_admin: { Args: { sql_text: string }; Returns: Json }
      has_role: {
        Args: {
          _role: Database["public"]["Enums"]["app_role"]
          _user_id: string
        }
        Returns: boolean
      }
      is_primary_admin_email: { Args: { _email: string }; Returns: boolean }
      normalize_torah_lexicon_term: { Args: { value: string }; Returns: string }
    }
    Enums: {
      app_role: "admin" | "moderator" | "user"
    }
    CompositeTypes: {
      [_ in never]: never
    }
  }
}

type DatabaseWithoutInternals = Omit<Database, "__InternalSupabase">

type DefaultSchema = DatabaseWithoutInternals[Extract<keyof Database, "public">]

export type Tables<
  DefaultSchemaTableNameOrOptions extends
    | keyof (DefaultSchema["Tables"] & DefaultSchema["Views"])
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends (DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof (DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"] &
        DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Views"])
    : never) = never,
> = DefaultSchemaTableNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? (DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"] &
      DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Views"])[TableName] extends {
      Row: infer R
    }
    ? R
    : never
  : DefaultSchemaTableNameOrOptions extends keyof (DefaultSchema["Tables"] &
        DefaultSchema["Views"])
    ? (DefaultSchema["Tables"] &
        DefaultSchema["Views"])[DefaultSchemaTableNameOrOptions] extends {
        Row: infer R
      }
      ? R
      : never
    : never

export type TablesInsert<
  DefaultSchemaTableNameOrOptions extends
    | keyof DefaultSchema["Tables"]
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends (DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"]
    : never) = never,
> = DefaultSchemaTableNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"][TableName] extends {
      Insert: infer I
    }
    ? I
    : never
  : DefaultSchemaTableNameOrOptions extends keyof DefaultSchema["Tables"]
    ? DefaultSchema["Tables"][DefaultSchemaTableNameOrOptions] extends {
        Insert: infer I
      }
      ? I
      : never
    : never

export type TablesUpdate<
  DefaultSchemaTableNameOrOptions extends
    | keyof DefaultSchema["Tables"]
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends (DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"]
    : never) = never,
> = DefaultSchemaTableNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"][TableName] extends {
      Update: infer U
    }
    ? U
    : never
  : DefaultSchemaTableNameOrOptions extends keyof DefaultSchema["Tables"]
    ? DefaultSchema["Tables"][DefaultSchemaTableNameOrOptions] extends {
        Update: infer U
      }
      ? U
      : never
    : never

export type Enums<
  DefaultSchemaEnumNameOrOptions extends
    | keyof DefaultSchema["Enums"]
    | { schema: keyof DatabaseWithoutInternals },
  EnumName extends (DefaultSchemaEnumNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaEnumNameOrOptions["schema"]]["Enums"]
    : never) = never,
> = DefaultSchemaEnumNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? DatabaseWithoutInternals[DefaultSchemaEnumNameOrOptions["schema"]]["Enums"][EnumName]
  : DefaultSchemaEnumNameOrOptions extends keyof DefaultSchema["Enums"]
    ? DefaultSchema["Enums"][DefaultSchemaEnumNameOrOptions]
    : never

export type CompositeTypes<
  PublicCompositeTypeNameOrOptions extends
    | keyof DefaultSchema["CompositeTypes"]
    | { schema: keyof DatabaseWithoutInternals },
  CompositeTypeName extends (PublicCompositeTypeNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[PublicCompositeTypeNameOrOptions["schema"]]["CompositeTypes"]
    : never) = never,
> = PublicCompositeTypeNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? DatabaseWithoutInternals[PublicCompositeTypeNameOrOptions["schema"]]["CompositeTypes"][CompositeTypeName]
  : PublicCompositeTypeNameOrOptions extends keyof DefaultSchema["CompositeTypes"]
    ? DefaultSchema["CompositeTypes"][PublicCompositeTypeNameOrOptions]
    : never

export const Constants = {
  public: {
    Enums: {
      app_role: ["admin", "moderator", "user"],
    },
  },
} as const

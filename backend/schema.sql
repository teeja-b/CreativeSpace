--
-- PostgreSQL database dump
--

\restrict C0YMudj3GHRE8QmIt7gfr1jmkw19P4VGGU20e2SfIiYFZ8JcMF7anjCvQerwG9d

-- Dumped from database version 17.12
-- Dumped by pg_dump version 18.6

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: public; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA public;


--
-- Name: SCHEMA public; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON SCHEMA public IS 'standard public schema';


--
-- Name: rls_auto_enable(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.rls_auto_enable() RETURNS event_trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    AS $$
DECLARE
  cmd record;
  tbl name;
BEGIN
  FOR cmd IN
    SELECT *
    FROM pg_event_trigger_ddl_commands()
    WHERE command_tag IN ('CREATE TABLE', 'CREATE TABLE AS', 'SELECT INTO')
      AND object_type IN ('table','partitioned table')
  LOOP
     IF cmd.schema_name IS NOT NULL AND cmd.schema_name IN ('public') AND cmd.schema_name NOT IN ('pg_catalog','information_schema') AND cmd.schema_name NOT LIKE 'pg_toast%' AND cmd.schema_name NOT LIKE 'pg_temp%' THEN
      BEGIN
        SELECT c.relname INTO tbl FROM pg_catalog.pg_class c WHERE c.oid = cmd.objid;
        EXECUTE format('alter table if exists %I.%I enable row level security', cmd.schema_name, tbl);
        RAISE LOG 'rls_auto_enable: enabled RLS on %', cmd.object_identity;
      EXCEPTION
        WHEN OTHERS THEN
          RAISE LOG 'rls_auto_enable: failed to enable RLS on %', cmd.object_identity;
      END;
     ELSE
        RAISE LOG 'rls_auto_enable: skip % (either system schema or not in enforced list: %.)', cmd.object_identity, cmd.schema_name;
     END IF;
  END LOOP;
END;
$$;


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: account_sanction; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.account_sanction (
    id integer NOT NULL,
    user_id integer NOT NULL,
    sanction_type character varying(30) NOT NULL,
    reason text,
    report_id integer,
    created_by integer,
    starts_at timestamp without time zone NOT NULL,
    ends_at timestamp without time zone,
    revoked_at timestamp without time zone,
    revoked_by integer,
    created_at timestamp without time zone NOT NULL
);
ALTER TABLE ONLY public.account_sanction ALTER COLUMN id SET (pg_attver=151014216);
ALTER TABLE ONLY public.account_sanction ALTER COLUMN user_id SET (pg_attver=151014216);
ALTER TABLE ONLY public.account_sanction ALTER COLUMN sanction_type SET (pg_attver=151014216);
ALTER TABLE ONLY public.account_sanction ALTER COLUMN reason SET (pg_attver=151014216);
ALTER TABLE ONLY public.account_sanction ALTER COLUMN report_id SET (pg_attver=151014216);
ALTER TABLE ONLY public.account_sanction ALTER COLUMN created_by SET (pg_attver=151014216);
ALTER TABLE ONLY public.account_sanction ALTER COLUMN starts_at SET (pg_attver=151014216);
ALTER TABLE ONLY public.account_sanction ALTER COLUMN ends_at SET (pg_attver=151014216);
ALTER TABLE ONLY public.account_sanction ALTER COLUMN revoked_at SET (pg_attver=151014216);
ALTER TABLE ONLY public.account_sanction ALTER COLUMN revoked_by SET (pg_attver=151014216);
ALTER TABLE ONLY public.account_sanction ALTER COLUMN created_at SET (pg_attver=151014216);


--
-- Name: account_sanction_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.account_sanction_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: account_sanction_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.account_sanction_id_seq OWNED BY public.account_sanction.id;


--
-- Name: admin_audit_log; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.admin_audit_log (
    id integer NOT NULL,
    admin_id integer,
    action character varying(40) NOT NULL,
    target_user_id integer,
    report_id integer,
    reason text,
    details text,
    created_at timestamp without time zone NOT NULL
);
ALTER TABLE ONLY public.admin_audit_log ALTER COLUMN id SET (pg_attver=151051352);
ALTER TABLE ONLY public.admin_audit_log ALTER COLUMN admin_id SET (pg_attver=151051352);
ALTER TABLE ONLY public.admin_audit_log ALTER COLUMN action SET (pg_attver=151051352);
ALTER TABLE ONLY public.admin_audit_log ALTER COLUMN target_user_id SET (pg_attver=151051352);
ALTER TABLE ONLY public.admin_audit_log ALTER COLUMN report_id SET (pg_attver=151051352);
ALTER TABLE ONLY public.admin_audit_log ALTER COLUMN reason SET (pg_attver=151051352);
ALTER TABLE ONLY public.admin_audit_log ALTER COLUMN details SET (pg_attver=151051352);
ALTER TABLE ONLY public.admin_audit_log ALTER COLUMN created_at SET (pg_attver=151051352);


--
-- Name: admin_audit_log_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.admin_audit_log_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: admin_audit_log_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.admin_audit_log_id_seq OWNED BY public.admin_audit_log.id;


--
-- Name: alembic_version; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);
ALTER TABLE ONLY public.alembic_version ALTER COLUMN version_num SET (pg_attver=151081408);


--
-- Name: app_notification; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.app_notification (
    id integer NOT NULL,
    user_id integer NOT NULL,
    kind character varying(40) NOT NULL,
    title character varying(200) NOT NULL,
    body character varying(500),
    data text,
    dedupe_key character varying(120),
    read_at timestamp without time zone,
    created_at timestamp without time zone NOT NULL
);
ALTER TABLE ONLY public.app_notification ALTER COLUMN id SET (pg_attver=151088216);
ALTER TABLE ONLY public.app_notification ALTER COLUMN user_id SET (pg_attver=151088216);
ALTER TABLE ONLY public.app_notification ALTER COLUMN kind SET (pg_attver=151088216);
ALTER TABLE ONLY public.app_notification ALTER COLUMN title SET (pg_attver=151088216);
ALTER TABLE ONLY public.app_notification ALTER COLUMN body SET (pg_attver=151088216);
ALTER TABLE ONLY public.app_notification ALTER COLUMN data SET (pg_attver=151088216);
ALTER TABLE ONLY public.app_notification ALTER COLUMN dedupe_key SET (pg_attver=151088216);
ALTER TABLE ONLY public.app_notification ALTER COLUMN read_at SET (pg_attver=151088216);
ALTER TABLE ONLY public.app_notification ALTER COLUMN created_at SET (pg_attver=151088216);


--
-- Name: app_notification_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.app_notification_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: app_notification_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.app_notification_id_seq OWNED BY public.app_notification.id;


--
-- Name: assignment; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.assignment (
    id integer NOT NULL,
    tutor_id integer NOT NULL,
    course_id integer,
    title character varying(200) NOT NULL,
    description text,
    due_date timestamp without time zone NOT NULL,
    max_score integer,
    created_at timestamp without time zone
);
ALTER TABLE ONLY public.assignment ALTER COLUMN id SET (pg_attver=151116864);
ALTER TABLE ONLY public.assignment ALTER COLUMN tutor_id SET (pg_attver=151116864);
ALTER TABLE ONLY public.assignment ALTER COLUMN course_id SET (pg_attver=151116864);
ALTER TABLE ONLY public.assignment ALTER COLUMN title SET (pg_attver=151116864);
ALTER TABLE ONLY public.assignment ALTER COLUMN description SET (pg_attver=151116864);
ALTER TABLE ONLY public.assignment ALTER COLUMN due_date SET (pg_attver=151116864);
ALTER TABLE ONLY public.assignment ALTER COLUMN max_score SET (pg_attver=151116864);
ALTER TABLE ONLY public.assignment ALTER COLUMN created_at SET (pg_attver=151116864);


--
-- Name: assignment_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.assignment_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: assignment_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.assignment_id_seq OWNED BY public.assignment.id;


--
-- Name: assignment_submission; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.assignment_submission (
    id integer NOT NULL,
    assignment_id integer NOT NULL,
    student_id integer NOT NULL,
    submitted_at timestamp without time zone,
    status character varying(20),
    score integer,
    grade character varying(5),
    feedback text,
    comments text,
    files text,
    rubric_scores text,
    late_submission boolean
);
ALTER TABLE ONLY public.assignment_submission ALTER COLUMN id SET (pg_attver=151141040);
ALTER TABLE ONLY public.assignment_submission ALTER COLUMN assignment_id SET (pg_attver=151141040);
ALTER TABLE ONLY public.assignment_submission ALTER COLUMN student_id SET (pg_attver=151141040);
ALTER TABLE ONLY public.assignment_submission ALTER COLUMN submitted_at SET (pg_attver=151141040);
ALTER TABLE ONLY public.assignment_submission ALTER COLUMN status SET (pg_attver=151141040);
ALTER TABLE ONLY public.assignment_submission ALTER COLUMN score SET (pg_attver=151141040);
ALTER TABLE ONLY public.assignment_submission ALTER COLUMN grade SET (pg_attver=151141040);
ALTER TABLE ONLY public.assignment_submission ALTER COLUMN feedback SET (pg_attver=151141040);
ALTER TABLE ONLY public.assignment_submission ALTER COLUMN comments SET (pg_attver=151141040);
ALTER TABLE ONLY public.assignment_submission ALTER COLUMN files SET (pg_attver=151141040);
ALTER TABLE ONLY public.assignment_submission ALTER COLUMN rubric_scores SET (pg_attver=151141040);
ALTER TABLE ONLY public.assignment_submission ALTER COLUMN late_submission SET (pg_attver=151141040);


--
-- Name: assignment_submission_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.assignment_submission_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: assignment_submission_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.assignment_submission_id_seq OWNED BY public.assignment_submission.id;


--
-- Name: booking; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.booking (
    id integer NOT NULL,
    tutor_id integer,
    student_id integer,
    subject character varying(100),
    date character varying(20),
    "time" character varying(20),
    duration integer,
    status character varying(20),
    notes character varying(500),
    reference character varying(20),
    tutor_profile_id integer,
    topic character varying(200),
    start_at timestamp without time zone,
    end_at timestamp without time zone,
    timezone character varying(64),
    mode character varying(20),
    requirements text,
    status_reason text,
    created_at timestamp without time zone,
    updated_at timestamp without time zone,
    cancelled_by integer,
    match_score double precision,
    student_rated_at timestamp without time zone,
    payment_status character varying(20) DEFAULT 'unpaid'::character varying,
    payment_token character varying(64),
    payment_token_expires_at timestamp without time zone,
    paid_at timestamp without time zone,
    payment_method character varying(30),
    payment_amount double precision,
    payment_currency character varying(3)
);
ALTER TABLE ONLY public.booking ALTER COLUMN id SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN tutor_id SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN student_id SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN subject SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN date SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN "time" SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN duration SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN status SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN notes SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN reference SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN tutor_profile_id SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN topic SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN start_at SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN end_at SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN timezone SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN mode SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN requirements SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN status_reason SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN created_at SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN updated_at SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN cancelled_by SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN match_score SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN student_rated_at SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN payment_status SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN payment_token SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN payment_token_expires_at SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN paid_at SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN payment_method SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN payment_amount SET (pg_attver=151167024);
ALTER TABLE ONLY public.booking ALTER COLUMN payment_currency SET (pg_attver=151167024);


--
-- Name: booking_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.booking_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: booking_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.booking_id_seq OWNED BY public.booking.id;


--
-- Name: call_session; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.call_session (
    id character varying(128) NOT NULL,
    caller_id integer NOT NULL,
    callee_id integer NOT NULL,
    status character varying(16) NOT NULL,
    created_at timestamp without time zone NOT NULL,
    expires_at timestamp without time zone NOT NULL,
    answered_at timestamp without time zone,
    ended_at timestamp without time zone,
    end_reason character varying(40),
    ended_by integer
);
ALTER TABLE ONLY public.call_session ALTER COLUMN id SET (pg_attver=151220112);
ALTER TABLE ONLY public.call_session ALTER COLUMN caller_id SET (pg_attver=151220112);
ALTER TABLE ONLY public.call_session ALTER COLUMN callee_id SET (pg_attver=151220112);
ALTER TABLE ONLY public.call_session ALTER COLUMN status SET (pg_attver=151220112);
ALTER TABLE ONLY public.call_session ALTER COLUMN created_at SET (pg_attver=151220112);
ALTER TABLE ONLY public.call_session ALTER COLUMN expires_at SET (pg_attver=151220112);
ALTER TABLE ONLY public.call_session ALTER COLUMN answered_at SET (pg_attver=151220112);
ALTER TABLE ONLY public.call_session ALTER COLUMN ended_at SET (pg_attver=151220112);
ALTER TABLE ONLY public.call_session ALTER COLUMN end_reason SET (pg_attver=151220112);
ALTER TABLE ONLY public.call_session ALTER COLUMN ended_by SET (pg_attver=151220112);


--
-- Name: chat_conversation; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.chat_conversation (
    id integer NOT NULL,
    user_id integer NOT NULL,
    title character varying(120) DEFAULT 'New chat'::character varying,
    requirements text,
    state text,
    created_at timestamp without time zone DEFAULT now(),
    updated_at timestamp without time zone DEFAULT now()
);
ALTER TABLE ONLY public.chat_conversation ALTER COLUMN id SET (pg_attver=151230328);
ALTER TABLE ONLY public.chat_conversation ALTER COLUMN user_id SET (pg_attver=151230328);
ALTER TABLE ONLY public.chat_conversation ALTER COLUMN title SET (pg_attver=151230328);
ALTER TABLE ONLY public.chat_conversation ALTER COLUMN requirements SET (pg_attver=151230328);
ALTER TABLE ONLY public.chat_conversation ALTER COLUMN state SET (pg_attver=151230328);
ALTER TABLE ONLY public.chat_conversation ALTER COLUMN created_at SET (pg_attver=151230328);
ALTER TABLE ONLY public.chat_conversation ALTER COLUMN updated_at SET (pg_attver=151230328);


--
-- Name: chat_conversation_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.chat_conversation_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: chat_conversation_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.chat_conversation_id_seq OWNED BY public.chat_conversation.id;


--
-- Name: chat_message; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.chat_message (
    id integer NOT NULL,
    conversation_id integer NOT NULL,
    role character varying(12) NOT NULL,
    kind character varying(24) DEFAULT 'message'::character varying,
    text text,
    payload text,
    created_at timestamp without time zone DEFAULT now()
);
ALTER TABLE ONLY public.chat_message ALTER COLUMN id SET (pg_attver=151257200);
ALTER TABLE ONLY public.chat_message ALTER COLUMN conversation_id SET (pg_attver=151257200);
ALTER TABLE ONLY public.chat_message ALTER COLUMN role SET (pg_attver=151257200);
ALTER TABLE ONLY public.chat_message ALTER COLUMN kind SET (pg_attver=151257200);
ALTER TABLE ONLY public.chat_message ALTER COLUMN text SET (pg_attver=151257200);
ALTER TABLE ONLY public.chat_message ALTER COLUMN payload SET (pg_attver=151257200);
ALTER TABLE ONLY public.chat_message ALTER COLUMN created_at SET (pg_attver=151257200);


--
-- Name: chat_message_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.chat_message_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: chat_message_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.chat_message_id_seq OWNED BY public.chat_message.id;


--
-- Name: conversation; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.conversation (
    id integer NOT NULL,
    participant1_id integer,
    participant2_id integer,
    last_message character varying(500),
    last_message_time timestamp without time zone
);
ALTER TABLE ONLY public.conversation ALTER COLUMN id SET (pg_attver=151285584);
ALTER TABLE ONLY public.conversation ALTER COLUMN participant1_id SET (pg_attver=151285584);
ALTER TABLE ONLY public.conversation ALTER COLUMN participant2_id SET (pg_attver=151285584);
ALTER TABLE ONLY public.conversation ALTER COLUMN last_message SET (pg_attver=151285584);
ALTER TABLE ONLY public.conversation ALTER COLUMN last_message_time SET (pg_attver=151285584);


--
-- Name: conversation_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.conversation_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: conversation_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.conversation_id_seq OWNED BY public.conversation.id;


--
-- Name: course; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.course (
    id integer NOT NULL,
    tutor_id integer NOT NULL,
    title character varying(200) NOT NULL,
    description text,
    category character varying(50),
    level character varying(50),
    duration character varying(50),
    price double precision,
    rating double precision,
    total_students integer,
    offline_available boolean,
    published boolean,
    created_at timestamp without time zone
);
ALTER TABLE ONLY public.course ALTER COLUMN id SET (pg_attver=151308000);
ALTER TABLE ONLY public.course ALTER COLUMN tutor_id SET (pg_attver=151308000);
ALTER TABLE ONLY public.course ALTER COLUMN title SET (pg_attver=151308000);
ALTER TABLE ONLY public.course ALTER COLUMN description SET (pg_attver=151308000);
ALTER TABLE ONLY public.course ALTER COLUMN category SET (pg_attver=151308000);
ALTER TABLE ONLY public.course ALTER COLUMN level SET (pg_attver=151308000);
ALTER TABLE ONLY public.course ALTER COLUMN duration SET (pg_attver=151308000);
ALTER TABLE ONLY public.course ALTER COLUMN price SET (pg_attver=151308000);
ALTER TABLE ONLY public.course ALTER COLUMN rating SET (pg_attver=151308000);
ALTER TABLE ONLY public.course ALTER COLUMN total_students SET (pg_attver=151308000);
ALTER TABLE ONLY public.course ALTER COLUMN offline_available SET (pg_attver=151308000);
ALTER TABLE ONLY public.course ALTER COLUMN published SET (pg_attver=151308000);
ALTER TABLE ONLY public.course ALTER COLUMN created_at SET (pg_attver=151308000);


--
-- Name: course_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.course_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: course_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.course_id_seq OWNED BY public.course.id;


--
-- Name: course_material; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.course_material (
    id integer NOT NULL,
    course_id integer NOT NULL,
    title character varying(200) NOT NULL,
    material_type character varying(50),
    file_path character varying(500),
    file_size integer,
    "order" integer,
    duration integer,
    created_at timestamp without time zone,
    section_id integer
);
ALTER TABLE ONLY public.course_material ALTER COLUMN id SET (pg_attver=151334712);
ALTER TABLE ONLY public.course_material ALTER COLUMN course_id SET (pg_attver=151334712);
ALTER TABLE ONLY public.course_material ALTER COLUMN title SET (pg_attver=151334712);
ALTER TABLE ONLY public.course_material ALTER COLUMN material_type SET (pg_attver=151334712);
ALTER TABLE ONLY public.course_material ALTER COLUMN file_path SET (pg_attver=151334712);
ALTER TABLE ONLY public.course_material ALTER COLUMN file_size SET (pg_attver=151334712);
ALTER TABLE ONLY public.course_material ALTER COLUMN "order" SET (pg_attver=151334712);
ALTER TABLE ONLY public.course_material ALTER COLUMN duration SET (pg_attver=151334712);
ALTER TABLE ONLY public.course_material ALTER COLUMN created_at SET (pg_attver=151334712);
ALTER TABLE ONLY public.course_material ALTER COLUMN section_id SET (pg_attver=151334712);


--
-- Name: course_material_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.course_material_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: course_material_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.course_material_id_seq OWNED BY public.course_material.id;


--
-- Name: course_section; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.course_section (
    id integer NOT NULL,
    course_id integer NOT NULL,
    title character varying(200) NOT NULL,
    description text,
    "order" integer,
    created_at timestamp without time zone
);
ALTER TABLE ONLY public.course_section ALTER COLUMN id SET (pg_attver=151365424);
ALTER TABLE ONLY public.course_section ALTER COLUMN course_id SET (pg_attver=151365424);
ALTER TABLE ONLY public.course_section ALTER COLUMN title SET (pg_attver=151365424);
ALTER TABLE ONLY public.course_section ALTER COLUMN description SET (pg_attver=151365424);
ALTER TABLE ONLY public.course_section ALTER COLUMN "order" SET (pg_attver=151365424);
ALTER TABLE ONLY public.course_section ALTER COLUMN created_at SET (pg_attver=151365424);


--
-- Name: course_section_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.course_section_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: course_section_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.course_section_id_seq OWNED BY public.course_section.id;


--
-- Name: enrollment; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.enrollment (
    id integer NOT NULL,
    student_id integer NOT NULL,
    course_id integer NOT NULL,
    enrolled_at timestamp without time zone,
    progress double precision,
    completed boolean,
    certificate_issued boolean
);
ALTER TABLE ONLY public.enrollment ALTER COLUMN id SET (pg_attver=151389048);
ALTER TABLE ONLY public.enrollment ALTER COLUMN student_id SET (pg_attver=151389048);
ALTER TABLE ONLY public.enrollment ALTER COLUMN course_id SET (pg_attver=151389048);
ALTER TABLE ONLY public.enrollment ALTER COLUMN enrolled_at SET (pg_attver=151389048);
ALTER TABLE ONLY public.enrollment ALTER COLUMN progress SET (pg_attver=151389048);
ALTER TABLE ONLY public.enrollment ALTER COLUMN completed SET (pg_attver=151389048);
ALTER TABLE ONLY public.enrollment ALTER COLUMN certificate_issued SET (pg_attver=151389048);


--
-- Name: enrollment_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.enrollment_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: enrollment_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.enrollment_id_seq OWNED BY public.enrollment.id;


--
-- Name: fcm_token; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.fcm_token (
    id integer NOT NULL,
    user_id integer NOT NULL,
    token character varying(500) NOT NULL,
    device_type character varying(50),
    created_at timestamp without time zone,
    last_used timestamp without time zone,
    is_active boolean
);
ALTER TABLE ONLY public.fcm_token ALTER COLUMN id SET (pg_attver=151404720);
ALTER TABLE ONLY public.fcm_token ALTER COLUMN user_id SET (pg_attver=151404720);
ALTER TABLE ONLY public.fcm_token ALTER COLUMN token SET (pg_attver=151404720);
ALTER TABLE ONLY public.fcm_token ALTER COLUMN device_type SET (pg_attver=151404720);
ALTER TABLE ONLY public.fcm_token ALTER COLUMN created_at SET (pg_attver=151404720);
ALTER TABLE ONLY public.fcm_token ALTER COLUMN last_used SET (pg_attver=151404720);
ALTER TABLE ONLY public.fcm_token ALTER COLUMN is_active SET (pg_attver=151404720);


--
-- Name: fcm_token_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.fcm_token_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: fcm_token_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.fcm_token_id_seq OWNED BY public.fcm_token.id;


--
-- Name: message; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.message (
    id integer NOT NULL,
    conversation_id integer,
    sender_id integer,
    text character varying(1000),
    "timestamp" timestamp without time zone,
    file_url character varying(500),
    file_type character varying(50),
    file_name character varying(255),
    moderation_status character varying(20) DEFAULT 'delivered'::character varying
);
ALTER TABLE ONLY public.message ALTER COLUMN id SET (pg_attver=151427824);
ALTER TABLE ONLY public.message ALTER COLUMN conversation_id SET (pg_attver=151427824);
ALTER TABLE ONLY public.message ALTER COLUMN sender_id SET (pg_attver=151427824);
ALTER TABLE ONLY public.message ALTER COLUMN text SET (pg_attver=151427824);
ALTER TABLE ONLY public.message ALTER COLUMN "timestamp" SET (pg_attver=151427824);
ALTER TABLE ONLY public.message ALTER COLUMN file_url SET (pg_attver=151427824);
ALTER TABLE ONLY public.message ALTER COLUMN file_type SET (pg_attver=151427824);
ALTER TABLE ONLY public.message ALTER COLUMN file_name SET (pg_attver=151427824);
ALTER TABLE ONLY public.message ALTER COLUMN moderation_status SET (pg_attver=151427824);


--
-- Name: message_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.message_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: message_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.message_id_seq OWNED BY public.message.id;


--
-- Name: moderation_result; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.moderation_result (
    id integer NOT NULL,
    message_id integer,
    conversation_id integer,
    sender_id integer,
    detected_language character varying(20) NOT NULL,
    language_segments text,
    category character varying(30) NOT NULL,
    severity character varying(10) NOT NULL,
    confidence double precision NOT NULL,
    decision character varying(10) NOT NULL,
    explanation text,
    engine character varying(20) NOT NULL,
    needs_human_review boolean NOT NULL,
    created_at timestamp without time zone NOT NULL
);
ALTER TABLE ONLY public.moderation_result ALTER COLUMN id SET (pg_attver=151453672);
ALTER TABLE ONLY public.moderation_result ALTER COLUMN message_id SET (pg_attver=151453672);
ALTER TABLE ONLY public.moderation_result ALTER COLUMN conversation_id SET (pg_attver=151453672);
ALTER TABLE ONLY public.moderation_result ALTER COLUMN sender_id SET (pg_attver=151453672);
ALTER TABLE ONLY public.moderation_result ALTER COLUMN detected_language SET (pg_attver=151453672);
ALTER TABLE ONLY public.moderation_result ALTER COLUMN language_segments SET (pg_attver=151453672);
ALTER TABLE ONLY public.moderation_result ALTER COLUMN category SET (pg_attver=151453672);
ALTER TABLE ONLY public.moderation_result ALTER COLUMN severity SET (pg_attver=151453672);
ALTER TABLE ONLY public.moderation_result ALTER COLUMN confidence SET (pg_attver=151453672);
ALTER TABLE ONLY public.moderation_result ALTER COLUMN decision SET (pg_attver=151453672);
ALTER TABLE ONLY public.moderation_result ALTER COLUMN explanation SET (pg_attver=151453672);
ALTER TABLE ONLY public.moderation_result ALTER COLUMN engine SET (pg_attver=151453672);
ALTER TABLE ONLY public.moderation_result ALTER COLUMN needs_human_review SET (pg_attver=151453672);
ALTER TABLE ONLY public.moderation_result ALTER COLUMN created_at SET (pg_attver=151453672);


--
-- Name: moderation_result_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.moderation_result_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: moderation_result_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.moderation_result_id_seq OWNED BY public.moderation_result.id;


--
-- Name: offline_download; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.offline_download (
    id integer NOT NULL,
    user_id integer NOT NULL,
    course_id integer NOT NULL,
    downloaded_at timestamp without time zone,
    expires_at timestamp without time zone
);
ALTER TABLE ONLY public.offline_download ALTER COLUMN id SET (pg_attver=151484520);
ALTER TABLE ONLY public.offline_download ALTER COLUMN user_id SET (pg_attver=151484520);
ALTER TABLE ONLY public.offline_download ALTER COLUMN course_id SET (pg_attver=151484520);
ALTER TABLE ONLY public.offline_download ALTER COLUMN downloaded_at SET (pg_attver=151484520);
ALTER TABLE ONLY public.offline_download ALTER COLUMN expires_at SET (pg_attver=151484520);


--
-- Name: offline_download_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.offline_download_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: offline_download_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.offline_download_id_seq OWNED BY public.offline_download.id;


--
-- Name: recommendation_feedback; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.recommendation_feedback (
    id integer NOT NULL,
    recommendation_log_id integer,
    student_user_id integer NOT NULL,
    tutor_user_id integer NOT NULL,
    suitable boolean,
    approach_matched boolean,
    lesson_completed boolean,
    satisfaction integer,
    would_book_again boolean,
    training_consent boolean,
    training_text text,
    created_at timestamp without time zone NOT NULL,
    CONSTRAINT ck_rec_feedback_satisfaction CHECK (((satisfaction IS NULL) OR ((satisfaction >= 1) AND (satisfaction <= 5))))
);
ALTER TABLE ONLY public.recommendation_feedback ALTER COLUMN id SET (pg_attver=151503112);
ALTER TABLE ONLY public.recommendation_feedback ALTER COLUMN recommendation_log_id SET (pg_attver=151503112);
ALTER TABLE ONLY public.recommendation_feedback ALTER COLUMN student_user_id SET (pg_attver=151503112);
ALTER TABLE ONLY public.recommendation_feedback ALTER COLUMN tutor_user_id SET (pg_attver=151503112);
ALTER TABLE ONLY public.recommendation_feedback ALTER COLUMN suitable SET (pg_attver=151503112);
ALTER TABLE ONLY public.recommendation_feedback ALTER COLUMN approach_matched SET (pg_attver=151503112);
ALTER TABLE ONLY public.recommendation_feedback ALTER COLUMN lesson_completed SET (pg_attver=151503112);
ALTER TABLE ONLY public.recommendation_feedback ALTER COLUMN satisfaction SET (pg_attver=151503112);
ALTER TABLE ONLY public.recommendation_feedback ALTER COLUMN would_book_again SET (pg_attver=151503112);
ALTER TABLE ONLY public.recommendation_feedback ALTER COLUMN training_consent SET (pg_attver=151503112);
ALTER TABLE ONLY public.recommendation_feedback ALTER COLUMN training_text SET (pg_attver=151503112);
ALTER TABLE ONLY public.recommendation_feedback ALTER COLUMN created_at SET (pg_attver=151503112);


--
-- Name: recommendation_feedback_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.recommendation_feedback_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: recommendation_feedback_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.recommendation_feedback_id_seq OWNED BY public.recommendation_feedback.id;


--
-- Name: recommendation_log; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.recommendation_log (
    id integer NOT NULL,
    student_user_id integer NOT NULL,
    mode character varying(20) NOT NULL,
    algorithm character varying(20) NOT NULL,
    semantic_status character varying(40),
    model character varying(120),
    semantic_weight double precision,
    results text NOT NULL,
    student_text text,
    created_at timestamp without time zone NOT NULL
);
ALTER TABLE ONLY public.recommendation_log ALTER COLUMN id SET (pg_attver=151547328);
ALTER TABLE ONLY public.recommendation_log ALTER COLUMN student_user_id SET (pg_attver=151547328);
ALTER TABLE ONLY public.recommendation_log ALTER COLUMN mode SET (pg_attver=151547328);
ALTER TABLE ONLY public.recommendation_log ALTER COLUMN algorithm SET (pg_attver=151547328);
ALTER TABLE ONLY public.recommendation_log ALTER COLUMN semantic_status SET (pg_attver=151547328);
ALTER TABLE ONLY public.recommendation_log ALTER COLUMN model SET (pg_attver=151547328);
ALTER TABLE ONLY public.recommendation_log ALTER COLUMN semantic_weight SET (pg_attver=151547328);
ALTER TABLE ONLY public.recommendation_log ALTER COLUMN results SET (pg_attver=151547328);
ALTER TABLE ONLY public.recommendation_log ALTER COLUMN student_text SET (pg_attver=151547328);
ALTER TABLE ONLY public.recommendation_log ALTER COLUMN created_at SET (pg_attver=151547328);


--
-- Name: recommendation_log_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.recommendation_log_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: recommendation_log_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.recommendation_log_id_seq OWNED BY public.recommendation_log.id;


--
-- Name: refresh_token; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.refresh_token (
    id integer NOT NULL,
    user_id integer NOT NULL,
    jti character varying(64) NOT NULL,
    token_hash character varying(64) NOT NULL,
    family_id character varying(64) NOT NULL,
    expires_at timestamp without time zone NOT NULL,
    revoked_at timestamp without time zone,
    replaced_by_jti character varying(64),
    created_at timestamp without time zone NOT NULL
);
ALTER TABLE ONLY public.refresh_token ALTER COLUMN id SET (pg_attver=151578032);
ALTER TABLE ONLY public.refresh_token ALTER COLUMN user_id SET (pg_attver=151578032);
ALTER TABLE ONLY public.refresh_token ALTER COLUMN jti SET (pg_attver=151578032);
ALTER TABLE ONLY public.refresh_token ALTER COLUMN token_hash SET (pg_attver=151578032);
ALTER TABLE ONLY public.refresh_token ALTER COLUMN family_id SET (pg_attver=151578032);
ALTER TABLE ONLY public.refresh_token ALTER COLUMN expires_at SET (pg_attver=151578032);
ALTER TABLE ONLY public.refresh_token ALTER COLUMN revoked_at SET (pg_attver=151578032);
ALTER TABLE ONLY public.refresh_token ALTER COLUMN replaced_by_jti SET (pg_attver=151578032);
ALTER TABLE ONLY public.refresh_token ALTER COLUMN created_at SET (pg_attver=151578032);


--
-- Name: refresh_token_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.refresh_token_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: refresh_token_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.refresh_token_id_seq OWNED BY public.refresh_token.id;


--
-- Name: report_status_history; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.report_status_history (
    id integer NOT NULL,
    report_id integer NOT NULL,
    old_status character varying(20),
    new_status character varying(20) NOT NULL,
    changed_by integer,
    reason text,
    created_at timestamp without time zone NOT NULL
);
ALTER TABLE ONLY public.report_status_history ALTER COLUMN id SET (pg_attver=151596936);
ALTER TABLE ONLY public.report_status_history ALTER COLUMN report_id SET (pg_attver=151596936);
ALTER TABLE ONLY public.report_status_history ALTER COLUMN old_status SET (pg_attver=151596936);
ALTER TABLE ONLY public.report_status_history ALTER COLUMN new_status SET (pg_attver=151596936);
ALTER TABLE ONLY public.report_status_history ALTER COLUMN changed_by SET (pg_attver=151596936);
ALTER TABLE ONLY public.report_status_history ALTER COLUMN reason SET (pg_attver=151596936);
ALTER TABLE ONLY public.report_status_history ALTER COLUMN created_at SET (pg_attver=151596936);


--
-- Name: report_status_history_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.report_status_history_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: report_status_history_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.report_status_history_id_seq OWNED BY public.report_status_history.id;


--
-- Name: revoked_access_token; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.revoked_access_token (
    id integer NOT NULL,
    jti character varying(64) NOT NULL,
    expires_at timestamp without time zone NOT NULL,
    created_at timestamp without time zone NOT NULL
);
ALTER TABLE ONLY public.revoked_access_token ALTER COLUMN id SET (pg_attver=151622768);
ALTER TABLE ONLY public.revoked_access_token ALTER COLUMN jti SET (pg_attver=151622768);
ALTER TABLE ONLY public.revoked_access_token ALTER COLUMN expires_at SET (pg_attver=151622768);
ALTER TABLE ONLY public.revoked_access_token ALTER COLUMN created_at SET (pg_attver=151622768);


--
-- Name: revoked_access_token_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.revoked_access_token_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: revoked_access_token_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.revoked_access_token_id_seq OWNED BY public.revoked_access_token.id;


--
-- Name: student_profile; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.student_profile (
    id integer NOT NULL,
    user_id integer NOT NULL,
    learning_style character varying(50),
    preferred_subjects text,
    skill_level character varying(50),
    learning_goals text,
    available_time character varying(50),
    preferred_languages text,
    survey_completed boolean,
    selected_goals text,
    tutor_gender_preference character varying(20),
    math_score integer,
    science_score integer,
    language_score integer,
    tech_score integer,
    motivation_level integer,
    bio text,
    weekly_study_hours character varying(20),
    preferred_session_length character varying(10),
    learning_pace character varying(20),
    college character varying(200),
    grade character varying(50)
);
ALTER TABLE ONLY public.student_profile ALTER COLUMN id SET (pg_attver=151640848);
ALTER TABLE ONLY public.student_profile ALTER COLUMN user_id SET (pg_attver=151640848);
ALTER TABLE ONLY public.student_profile ALTER COLUMN learning_style SET (pg_attver=151640848);
ALTER TABLE ONLY public.student_profile ALTER COLUMN preferred_subjects SET (pg_attver=151640848);
ALTER TABLE ONLY public.student_profile ALTER COLUMN skill_level SET (pg_attver=151640848);
ALTER TABLE ONLY public.student_profile ALTER COLUMN learning_goals SET (pg_attver=151640848);
ALTER TABLE ONLY public.student_profile ALTER COLUMN available_time SET (pg_attver=151640848);
ALTER TABLE ONLY public.student_profile ALTER COLUMN preferred_languages SET (pg_attver=151640848);
ALTER TABLE ONLY public.student_profile ALTER COLUMN survey_completed SET (pg_attver=151640848);
ALTER TABLE ONLY public.student_profile ALTER COLUMN selected_goals SET (pg_attver=151640848);
ALTER TABLE ONLY public.student_profile ALTER COLUMN tutor_gender_preference SET (pg_attver=151640848);
ALTER TABLE ONLY public.student_profile ALTER COLUMN math_score SET (pg_attver=151640848);
ALTER TABLE ONLY public.student_profile ALTER COLUMN science_score SET (pg_attver=151640848);
ALTER TABLE ONLY public.student_profile ALTER COLUMN language_score SET (pg_attver=151640848);
ALTER TABLE ONLY public.student_profile ALTER COLUMN tech_score SET (pg_attver=151640848);
ALTER TABLE ONLY public.student_profile ALTER COLUMN motivation_level SET (pg_attver=151640848);
ALTER TABLE ONLY public.student_profile ALTER COLUMN bio SET (pg_attver=151640848);
ALTER TABLE ONLY public.student_profile ALTER COLUMN weekly_study_hours SET (pg_attver=151640848);
ALTER TABLE ONLY public.student_profile ALTER COLUMN preferred_session_length SET (pg_attver=151640848);
ALTER TABLE ONLY public.student_profile ALTER COLUMN learning_pace SET (pg_attver=151640848);
ALTER TABLE ONLY public.student_profile ALTER COLUMN college SET (pg_attver=151640848);
ALTER TABLE ONLY public.student_profile ALTER COLUMN grade SET (pg_attver=151640848);


--
-- Name: student_profile_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.student_profile_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: student_profile_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.student_profile_id_seq OWNED BY public.student_profile.id;


--
-- Name: tutor_availability_rule; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.tutor_availability_rule (
    id integer NOT NULL,
    tutor_user_id integer NOT NULL,
    weekday integer,
    specific_date date,
    start_time time without time zone NOT NULL,
    end_time time without time zone NOT NULL,
    timezone character varying(64) NOT NULL,
    created_at timestamp without time zone NOT NULL,
    CONSTRAINT ck_avail_rule_kind CHECK (((weekday IS NULL) <> (specific_date IS NULL))),
    CONSTRAINT ck_avail_rule_times CHECK ((start_time < end_time)),
    CONSTRAINT ck_avail_rule_weekday CHECK (((weekday IS NULL) OR ((weekday >= 0) AND (weekday <= 6))))
);
ALTER TABLE ONLY public.tutor_availability_rule ALTER COLUMN id SET (pg_attver=151671592);
ALTER TABLE ONLY public.tutor_availability_rule ALTER COLUMN tutor_user_id SET (pg_attver=151671592);
ALTER TABLE ONLY public.tutor_availability_rule ALTER COLUMN weekday SET (pg_attver=151671592);
ALTER TABLE ONLY public.tutor_availability_rule ALTER COLUMN specific_date SET (pg_attver=151671592);
ALTER TABLE ONLY public.tutor_availability_rule ALTER COLUMN start_time SET (pg_attver=151671592);
ALTER TABLE ONLY public.tutor_availability_rule ALTER COLUMN end_time SET (pg_attver=151671592);
ALTER TABLE ONLY public.tutor_availability_rule ALTER COLUMN timezone SET (pg_attver=151671592);
ALTER TABLE ONLY public.tutor_availability_rule ALTER COLUMN created_at SET (pg_attver=151671592);


--
-- Name: tutor_availability_rule_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.tutor_availability_rule_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: tutor_availability_rule_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.tutor_availability_rule_id_seq OWNED BY public.tutor_availability_rule.id;


--
-- Name: tutor_embedding; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.tutor_embedding (
    id integer NOT NULL,
    tutor_profile_id integer NOT NULL,
    model character varying(120) NOT NULL,
    text_hash character varying(64) NOT NULL,
    dims integer NOT NULL,
    vector text NOT NULL,
    updated_at timestamp without time zone NOT NULL
);
ALTER TABLE ONLY public.tutor_embedding ALTER COLUMN id SET (pg_attver=151696848);
ALTER TABLE ONLY public.tutor_embedding ALTER COLUMN tutor_profile_id SET (pg_attver=151696848);
ALTER TABLE ONLY public.tutor_embedding ALTER COLUMN model SET (pg_attver=151696848);
ALTER TABLE ONLY public.tutor_embedding ALTER COLUMN text_hash SET (pg_attver=151696848);
ALTER TABLE ONLY public.tutor_embedding ALTER COLUMN dims SET (pg_attver=151696848);
ALTER TABLE ONLY public.tutor_embedding ALTER COLUMN vector SET (pg_attver=151696848);
ALTER TABLE ONLY public.tutor_embedding ALTER COLUMN updated_at SET (pg_attver=151696848);


--
-- Name: tutor_embedding_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.tutor_embedding_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: tutor_embedding_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.tutor_embedding_id_seq OWNED BY public.tutor_embedding.id;


--
-- Name: tutor_profile; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.tutor_profile (
    id integer NOT NULL,
    user_id integer NOT NULL,
    expertise text,
    bio text,
    hourly_rate double precision,
    rating double precision,
    total_sessions integer,
    languages text,
    availability text,
    verified boolean,
    teaching_style character varying(50),
    years_experience character varying(10),
    education text,
    certifications text,
    specializations text,
    teaching_philosophy text,
    min_session_length character varying(10),
    max_students character varying(10),
    preferred_age_groups text,
    support_needs text,
    teaching_levels text,
    exam_boards text,
    price_currency character varying(3),
    modality character varying(20),
    location character varying(120),
    topics text
);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN id SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN user_id SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN expertise SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN bio SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN hourly_rate SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN rating SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN total_sessions SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN languages SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN availability SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN verified SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN teaching_style SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN years_experience SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN education SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN certifications SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN specializations SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN teaching_philosophy SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN min_session_length SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN max_students SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN preferred_age_groups SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN support_needs SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN teaching_levels SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN exam_boards SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN price_currency SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN modality SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN location SET (pg_attver=151723400);
ALTER TABLE ONLY public.tutor_profile ALTER COLUMN topics SET (pg_attver=151723400);


--
-- Name: tutor_profile_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.tutor_profile_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: tutor_profile_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.tutor_profile_id_seq OWNED BY public.tutor_profile.id;


--
-- Name: tutor_unavailable_date; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.tutor_unavailable_date (
    id integer NOT NULL,
    tutor_user_id integer NOT NULL,
    date date NOT NULL,
    reason character varying(200),
    created_at timestamp without time zone NOT NULL
);
ALTER TABLE ONLY public.tutor_unavailable_date ALTER COLUMN id SET (pg_attver=151754360);
ALTER TABLE ONLY public.tutor_unavailable_date ALTER COLUMN tutor_user_id SET (pg_attver=151754360);
ALTER TABLE ONLY public.tutor_unavailable_date ALTER COLUMN date SET (pg_attver=151754360);
ALTER TABLE ONLY public.tutor_unavailable_date ALTER COLUMN reason SET (pg_attver=151754360);
ALTER TABLE ONLY public.tutor_unavailable_date ALTER COLUMN created_at SET (pg_attver=151754360);


--
-- Name: tutor_unavailable_date_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.tutor_unavailable_date_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: tutor_unavailable_date_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.tutor_unavailable_date_id_seq OWNED BY public.tutor_unavailable_date.id;


--
-- Name: tutoring_session; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.tutoring_session (
    id integer NOT NULL,
    student_id integer NOT NULL,
    tutor_user_id integer NOT NULL,
    conversation_id integer,
    started_at timestamp without time zone DEFAULT (now() AT TIME ZONE 'utc'::text),
    expires_at timestamp without time zone NOT NULL,
    status character varying(20) DEFAULT 'active'::character varying,
    reopened_at timestamp without time zone,
    reopened_by integer,
    booking_id integer
);
ALTER TABLE ONLY public.tutoring_session ALTER COLUMN id SET (pg_attver=151803520);
ALTER TABLE ONLY public.tutoring_session ALTER COLUMN student_id SET (pg_attver=151803520);
ALTER TABLE ONLY public.tutoring_session ALTER COLUMN tutor_user_id SET (pg_attver=151803520);
ALTER TABLE ONLY public.tutoring_session ALTER COLUMN conversation_id SET (pg_attver=151803520);
ALTER TABLE ONLY public.tutoring_session ALTER COLUMN started_at SET (pg_attver=151803520);
ALTER TABLE ONLY public.tutoring_session ALTER COLUMN expires_at SET (pg_attver=151803520);
ALTER TABLE ONLY public.tutoring_session ALTER COLUMN status SET (pg_attver=151803520);
ALTER TABLE ONLY public.tutoring_session ALTER COLUMN reopened_at SET (pg_attver=151803520);
ALTER TABLE ONLY public.tutoring_session ALTER COLUMN reopened_by SET (pg_attver=151803520);
ALTER TABLE ONLY public.tutoring_session ALTER COLUMN booking_id SET (pg_attver=151803520);


--
-- Name: tutoring_session_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.tutoring_session_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: tutoring_session_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.tutoring_session_id_seq OWNED BY public.tutoring_session.id;


--
-- Name: user; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public."user" (
    id integer NOT NULL,
    email character varying(120) NOT NULL,
    password_hash character varying(255) NOT NULL,
    user_type character varying(20) NOT NULL,
    full_name character varying(100) NOT NULL,
    country_code character varying(5),
    income_level character varying(50),
    phone_verified boolean,
    created_at timestamp without time zone,
    email_verified boolean,
    email_verification_token character varying(100),
    reset_password_token character varying(100),
    reset_password_expires timestamp without time zone,
    failed_login_attempts integer,
    account_locked_until timestamp without time zone,
    phone character varying(20),
    location character varying(100),
    date_of_birth date,
    gender character varying(20),
    country character varying(100),
    state character varying(100),
    district character varying(100)
);
ALTER TABLE ONLY public."user" ALTER COLUMN id SET (pg_attver=151829976);
ALTER TABLE ONLY public."user" ALTER COLUMN email SET (pg_attver=151829976);
ALTER TABLE ONLY public."user" ALTER COLUMN password_hash SET (pg_attver=151829976);
ALTER TABLE ONLY public."user" ALTER COLUMN user_type SET (pg_attver=151829976);
ALTER TABLE ONLY public."user" ALTER COLUMN full_name SET (pg_attver=151829976);
ALTER TABLE ONLY public."user" ALTER COLUMN country_code SET (pg_attver=151829976);
ALTER TABLE ONLY public."user" ALTER COLUMN income_level SET (pg_attver=151829976);
ALTER TABLE ONLY public."user" ALTER COLUMN phone_verified SET (pg_attver=151829976);
ALTER TABLE ONLY public."user" ALTER COLUMN created_at SET (pg_attver=151829976);
ALTER TABLE ONLY public."user" ALTER COLUMN email_verified SET (pg_attver=151829976);
ALTER TABLE ONLY public."user" ALTER COLUMN email_verification_token SET (pg_attver=151829976);
ALTER TABLE ONLY public."user" ALTER COLUMN reset_password_token SET (pg_attver=151829976);
ALTER TABLE ONLY public."user" ALTER COLUMN reset_password_expires SET (pg_attver=151829976);
ALTER TABLE ONLY public."user" ALTER COLUMN failed_login_attempts SET (pg_attver=151829976);
ALTER TABLE ONLY public."user" ALTER COLUMN account_locked_until SET (pg_attver=151829976);
ALTER TABLE ONLY public."user" ALTER COLUMN phone SET (pg_attver=151829976);
ALTER TABLE ONLY public."user" ALTER COLUMN location SET (pg_attver=151829976);
ALTER TABLE ONLY public."user" ALTER COLUMN date_of_birth SET (pg_attver=151829976);
ALTER TABLE ONLY public."user" ALTER COLUMN gender SET (pg_attver=151829976);
ALTER TABLE ONLY public."user" ALTER COLUMN country SET (pg_attver=151829976);
ALTER TABLE ONLY public."user" ALTER COLUMN state SET (pg_attver=151829976);
ALTER TABLE ONLY public."user" ALTER COLUMN district SET (pg_attver=151829976);


--
-- Name: user_block; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.user_block (
    id integer NOT NULL,
    blocker_id integer NOT NULL,
    blocked_id integer NOT NULL,
    created_at timestamp without time zone NOT NULL,
    CONSTRAINT ck_user_block_not_self CHECK ((blocker_id <> blocked_id))
);
ALTER TABLE ONLY public.user_block ALTER COLUMN id SET (pg_attver=151860216);
ALTER TABLE ONLY public.user_block ALTER COLUMN blocker_id SET (pg_attver=151860216);
ALTER TABLE ONLY public.user_block ALTER COLUMN blocked_id SET (pg_attver=151860216);
ALTER TABLE ONLY public.user_block ALTER COLUMN created_at SET (pg_attver=151860216);


--
-- Name: user_block_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.user_block_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: user_block_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.user_block_id_seq OWNED BY public.user_block.id;


--
-- Name: user_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.user_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: user_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.user_id_seq OWNED BY public."user".id;


--
-- Name: user_report; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.user_report (
    id integer NOT NULL,
    reference character varying(20) NOT NULL,
    source character varying(10) NOT NULL,
    reporter_id integer,
    reported_user_id integer,
    conversation_id integer,
    message_id integer,
    category character varying(30) NOT NULL,
    description text,
    severity character varying(10) NOT NULL,
    severity_rank integer NOT NULL,
    is_child_safety boolean NOT NULL,
    status character varying(20) NOT NULL,
    status_reason text,
    moderation_result_id integer,
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone NOT NULL
);
ALTER TABLE ONLY public.user_report ALTER COLUMN id SET (pg_attver=167780776);
ALTER TABLE ONLY public.user_report ALTER COLUMN reference SET (pg_attver=167780776);
ALTER TABLE ONLY public.user_report ALTER COLUMN source SET (pg_attver=167780776);
ALTER TABLE ONLY public.user_report ALTER COLUMN reporter_id SET (pg_attver=167780776);
ALTER TABLE ONLY public.user_report ALTER COLUMN reported_user_id SET (pg_attver=167780776);
ALTER TABLE ONLY public.user_report ALTER COLUMN conversation_id SET (pg_attver=167780776);
ALTER TABLE ONLY public.user_report ALTER COLUMN message_id SET (pg_attver=167780776);
ALTER TABLE ONLY public.user_report ALTER COLUMN category SET (pg_attver=167780776);
ALTER TABLE ONLY public.user_report ALTER COLUMN description SET (pg_attver=167780776);
ALTER TABLE ONLY public.user_report ALTER COLUMN severity SET (pg_attver=167780776);
ALTER TABLE ONLY public.user_report ALTER COLUMN severity_rank SET (pg_attver=167780776);
ALTER TABLE ONLY public.user_report ALTER COLUMN is_child_safety SET (pg_attver=167780776);
ALTER TABLE ONLY public.user_report ALTER COLUMN status SET (pg_attver=167780776);
ALTER TABLE ONLY public.user_report ALTER COLUMN status_reason SET (pg_attver=167780776);
ALTER TABLE ONLY public.user_report ALTER COLUMN moderation_result_id SET (pg_attver=167780776);
ALTER TABLE ONLY public.user_report ALTER COLUMN created_at SET (pg_attver=167780776);
ALTER TABLE ONLY public.user_report ALTER COLUMN updated_at SET (pg_attver=167780776);


--
-- Name: user_report_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.user_report_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: user_report_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.user_report_id_seq OWNED BY public.user_report.id;


--
-- Name: account_sanction id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.account_sanction ALTER COLUMN id SET DEFAULT nextval('public.account_sanction_id_seq'::regclass);


--
-- Name: admin_audit_log id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.admin_audit_log ALTER COLUMN id SET DEFAULT nextval('public.admin_audit_log_id_seq'::regclass);


--
-- Name: app_notification id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.app_notification ALTER COLUMN id SET DEFAULT nextval('public.app_notification_id_seq'::regclass);


--
-- Name: assignment id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assignment ALTER COLUMN id SET DEFAULT nextval('public.assignment_id_seq'::regclass);


--
-- Name: assignment_submission id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assignment_submission ALTER COLUMN id SET DEFAULT nextval('public.assignment_submission_id_seq'::regclass);


--
-- Name: booking id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.booking ALTER COLUMN id SET DEFAULT nextval('public.booking_id_seq'::regclass);


--
-- Name: chat_conversation id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.chat_conversation ALTER COLUMN id SET DEFAULT nextval('public.chat_conversation_id_seq'::regclass);


--
-- Name: chat_message id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.chat_message ALTER COLUMN id SET DEFAULT nextval('public.chat_message_id_seq'::regclass);


--
-- Name: conversation id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.conversation ALTER COLUMN id SET DEFAULT nextval('public.conversation_id_seq'::regclass);


--
-- Name: course id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.course ALTER COLUMN id SET DEFAULT nextval('public.course_id_seq'::regclass);


--
-- Name: course_material id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.course_material ALTER COLUMN id SET DEFAULT nextval('public.course_material_id_seq'::regclass);


--
-- Name: course_section id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.course_section ALTER COLUMN id SET DEFAULT nextval('public.course_section_id_seq'::regclass);


--
-- Name: enrollment id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.enrollment ALTER COLUMN id SET DEFAULT nextval('public.enrollment_id_seq'::regclass);


--
-- Name: fcm_token id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fcm_token ALTER COLUMN id SET DEFAULT nextval('public.fcm_token_id_seq'::regclass);


--
-- Name: message id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.message ALTER COLUMN id SET DEFAULT nextval('public.message_id_seq'::regclass);


--
-- Name: moderation_result id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.moderation_result ALTER COLUMN id SET DEFAULT nextval('public.moderation_result_id_seq'::regclass);


--
-- Name: offline_download id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.offline_download ALTER COLUMN id SET DEFAULT nextval('public.offline_download_id_seq'::regclass);


--
-- Name: recommendation_feedback id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recommendation_feedback ALTER COLUMN id SET DEFAULT nextval('public.recommendation_feedback_id_seq'::regclass);


--
-- Name: recommendation_log id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recommendation_log ALTER COLUMN id SET DEFAULT nextval('public.recommendation_log_id_seq'::regclass);


--
-- Name: refresh_token id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.refresh_token ALTER COLUMN id SET DEFAULT nextval('public.refresh_token_id_seq'::regclass);


--
-- Name: report_status_history id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.report_status_history ALTER COLUMN id SET DEFAULT nextval('public.report_status_history_id_seq'::regclass);


--
-- Name: revoked_access_token id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.revoked_access_token ALTER COLUMN id SET DEFAULT nextval('public.revoked_access_token_id_seq'::regclass);


--
-- Name: student_profile id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.student_profile ALTER COLUMN id SET DEFAULT nextval('public.student_profile_id_seq'::regclass);


--
-- Name: tutor_availability_rule id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tutor_availability_rule ALTER COLUMN id SET DEFAULT nextval('public.tutor_availability_rule_id_seq'::regclass);


--
-- Name: tutor_embedding id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tutor_embedding ALTER COLUMN id SET DEFAULT nextval('public.tutor_embedding_id_seq'::regclass);


--
-- Name: tutor_profile id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tutor_profile ALTER COLUMN id SET DEFAULT nextval('public.tutor_profile_id_seq'::regclass);


--
-- Name: tutor_unavailable_date id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tutor_unavailable_date ALTER COLUMN id SET DEFAULT nextval('public.tutor_unavailable_date_id_seq'::regclass);


--
-- Name: tutoring_session id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tutoring_session ALTER COLUMN id SET DEFAULT nextval('public.tutoring_session_id_seq'::regclass);


--
-- Name: user id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public."user" ALTER COLUMN id SET DEFAULT nextval('public.user_id_seq'::regclass);


--
-- Name: user_block id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_block ALTER COLUMN id SET DEFAULT nextval('public.user_block_id_seq'::regclass);


--
-- Name: user_report id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_report ALTER COLUMN id SET DEFAULT nextval('public.user_report_id_seq'::regclass);


--
-- Name: account_sanction account_sanction_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.account_sanction
    ADD CONSTRAINT account_sanction_pkey PRIMARY KEY (id);


--
-- Name: admin_audit_log admin_audit_log_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.admin_audit_log
    ADD CONSTRAINT admin_audit_log_pkey PRIMARY KEY (id);


--
-- Name: alembic_version alembic_version_pkc; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);


--
-- Name: app_notification app_notification_dedupe_key_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.app_notification
    ADD CONSTRAINT app_notification_dedupe_key_key UNIQUE (dedupe_key);


--
-- Name: app_notification app_notification_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.app_notification
    ADD CONSTRAINT app_notification_pkey PRIMARY KEY (id);


--
-- Name: assignment assignment_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assignment
    ADD CONSTRAINT assignment_pkey PRIMARY KEY (id);


--
-- Name: assignment_submission assignment_submission_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assignment_submission
    ADD CONSTRAINT assignment_submission_pkey PRIMARY KEY (id);


--
-- Name: booking booking_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.booking
    ADD CONSTRAINT booking_pkey PRIMARY KEY (id);


--
-- Name: call_session call_session_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.call_session
    ADD CONSTRAINT call_session_pkey PRIMARY KEY (id);


--
-- Name: chat_conversation chat_conversation_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.chat_conversation
    ADD CONSTRAINT chat_conversation_pkey PRIMARY KEY (id);


--
-- Name: chat_message chat_message_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.chat_message
    ADD CONSTRAINT chat_message_pkey PRIMARY KEY (id);


--
-- Name: conversation conversation_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.conversation
    ADD CONSTRAINT conversation_pkey PRIMARY KEY (id);


--
-- Name: course_material course_material_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.course_material
    ADD CONSTRAINT course_material_pkey PRIMARY KEY (id);


--
-- Name: course course_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.course
    ADD CONSTRAINT course_pkey PRIMARY KEY (id);


--
-- Name: course_section course_section_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.course_section
    ADD CONSTRAINT course_section_pkey PRIMARY KEY (id);


--
-- Name: enrollment enrollment_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.enrollment
    ADD CONSTRAINT enrollment_pkey PRIMARY KEY (id);


--
-- Name: fcm_token fcm_token_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fcm_token
    ADD CONSTRAINT fcm_token_pkey PRIMARY KEY (id);


--
-- Name: fcm_token fcm_token_token_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fcm_token
    ADD CONSTRAINT fcm_token_token_key UNIQUE (token);


--
-- Name: message message_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.message
    ADD CONSTRAINT message_pkey PRIMARY KEY (id);


--
-- Name: moderation_result moderation_result_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.moderation_result
    ADD CONSTRAINT moderation_result_pkey PRIMARY KEY (id);


--
-- Name: offline_download offline_download_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.offline_download
    ADD CONSTRAINT offline_download_pkey PRIMARY KEY (id);


--
-- Name: recommendation_feedback recommendation_feedback_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recommendation_feedback
    ADD CONSTRAINT recommendation_feedback_pkey PRIMARY KEY (id);


--
-- Name: recommendation_log recommendation_log_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recommendation_log
    ADD CONSTRAINT recommendation_log_pkey PRIMARY KEY (id);


--
-- Name: refresh_token refresh_token_jti_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.refresh_token
    ADD CONSTRAINT refresh_token_jti_key UNIQUE (jti);


--
-- Name: refresh_token refresh_token_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.refresh_token
    ADD CONSTRAINT refresh_token_pkey PRIMARY KEY (id);


--
-- Name: refresh_token refresh_token_token_hash_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.refresh_token
    ADD CONSTRAINT refresh_token_token_hash_key UNIQUE (token_hash);


--
-- Name: report_status_history report_status_history_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.report_status_history
    ADD CONSTRAINT report_status_history_pkey PRIMARY KEY (id);


--
-- Name: revoked_access_token revoked_access_token_jti_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.revoked_access_token
    ADD CONSTRAINT revoked_access_token_jti_key UNIQUE (jti);


--
-- Name: revoked_access_token revoked_access_token_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.revoked_access_token
    ADD CONSTRAINT revoked_access_token_pkey PRIMARY KEY (id);


--
-- Name: student_profile student_profile_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.student_profile
    ADD CONSTRAINT student_profile_pkey PRIMARY KEY (id);


--
-- Name: tutor_availability_rule tutor_availability_rule_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tutor_availability_rule
    ADD CONSTRAINT tutor_availability_rule_pkey PRIMARY KEY (id);


--
-- Name: tutor_embedding tutor_embedding_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tutor_embedding
    ADD CONSTRAINT tutor_embedding_pkey PRIMARY KEY (id);


--
-- Name: tutor_profile tutor_profile_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tutor_profile
    ADD CONSTRAINT tutor_profile_pkey PRIMARY KEY (id);


--
-- Name: tutor_unavailable_date tutor_unavailable_date_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tutor_unavailable_date
    ADD CONSTRAINT tutor_unavailable_date_pkey PRIMARY KEY (id);


--
-- Name: tutoring_session tutoring_session_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tutoring_session
    ADD CONSTRAINT tutoring_session_pkey PRIMARY KEY (id);


--
-- Name: tutor_embedding uq_tutor_embedding_model; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tutor_embedding
    ADD CONSTRAINT uq_tutor_embedding_model UNIQUE (tutor_profile_id, model);


--
-- Name: tutor_unavailable_date uq_tutor_unavailable_date; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tutor_unavailable_date
    ADD CONSTRAINT uq_tutor_unavailable_date UNIQUE (tutor_user_id, date);


--
-- Name: user_block uq_user_block_pair; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_block
    ADD CONSTRAINT uq_user_block_pair UNIQUE (blocker_id, blocked_id);


--
-- Name: user_block user_block_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_block
    ADD CONSTRAINT user_block_pkey PRIMARY KEY (id);


--
-- Name: user user_email_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public."user"
    ADD CONSTRAINT user_email_key UNIQUE (email);


--
-- Name: user user_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public."user"
    ADD CONSTRAINT user_pkey PRIMARY KEY (id);


--
-- Name: user_report user_report_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_report
    ADD CONSTRAINT user_report_pkey PRIMARY KEY (id);


--
-- Name: user_report user_report_reference_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_report
    ADD CONSTRAINT user_report_reference_key UNIQUE (reference);


--
-- Name: ix_account_sanction_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_account_sanction_user_id ON public.account_sanction USING btree (user_id);


--
-- Name: ix_admin_audit_log_admin_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_admin_audit_log_admin_id ON public.admin_audit_log USING btree (admin_id);


--
-- Name: ix_admin_audit_log_created_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_admin_audit_log_created_at ON public.admin_audit_log USING btree (created_at);


--
-- Name: ix_admin_audit_log_report_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_admin_audit_log_report_id ON public.admin_audit_log USING btree (report_id);


--
-- Name: ix_admin_audit_log_target_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_admin_audit_log_target_user_id ON public.admin_audit_log USING btree (target_user_id);


--
-- Name: ix_app_notification_created_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_app_notification_created_at ON public.app_notification USING btree (created_at);


--
-- Name: ix_app_notification_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_app_notification_user_id ON public.app_notification USING btree (user_id);


--
-- Name: ix_booking_start_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_booking_start_at ON public.booking USING btree (start_at);


--
-- Name: ix_booking_student_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_booking_student_status ON public.booking USING btree (student_id, status);


--
-- Name: ix_booking_tutor_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_booking_tutor_status ON public.booking USING btree (tutor_id, status);


--
-- Name: ix_call_session_callee_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_call_session_callee_id ON public.call_session USING btree (callee_id);


--
-- Name: ix_call_session_caller_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_call_session_caller_id ON public.call_session USING btree (caller_id);


--
-- Name: ix_call_session_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_call_session_status ON public.call_session USING btree (status);


--
-- Name: ix_chat_conversation_updated_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_chat_conversation_updated_at ON public.chat_conversation USING btree (updated_at);


--
-- Name: ix_chat_conversation_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_chat_conversation_user_id ON public.chat_conversation USING btree (user_id);


--
-- Name: ix_chat_message_conversation_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_chat_message_conversation_id ON public.chat_message USING btree (conversation_id);


--
-- Name: ix_moderation_result_conversation_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_moderation_result_conversation_id ON public.moderation_result USING btree (conversation_id);


--
-- Name: ix_moderation_result_created_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_moderation_result_created_at ON public.moderation_result USING btree (created_at);


--
-- Name: ix_moderation_result_decision; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_moderation_result_decision ON public.moderation_result USING btree (decision);


--
-- Name: ix_moderation_result_message_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_moderation_result_message_id ON public.moderation_result USING btree (message_id);


--
-- Name: ix_moderation_result_sender_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_moderation_result_sender_id ON public.moderation_result USING btree (sender_id);


--
-- Name: ix_recommendation_feedback_recommendation_log_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_recommendation_feedback_recommendation_log_id ON public.recommendation_feedback USING btree (recommendation_log_id);


--
-- Name: ix_recommendation_feedback_student_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_recommendation_feedback_student_user_id ON public.recommendation_feedback USING btree (student_user_id);


--
-- Name: ix_recommendation_feedback_tutor_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_recommendation_feedback_tutor_user_id ON public.recommendation_feedback USING btree (tutor_user_id);


--
-- Name: ix_recommendation_log_created_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_recommendation_log_created_at ON public.recommendation_log USING btree (created_at);


--
-- Name: ix_recommendation_log_student_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_recommendation_log_student_user_id ON public.recommendation_log USING btree (student_user_id);


--
-- Name: ix_refresh_token_family_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_refresh_token_family_id ON public.refresh_token USING btree (family_id);


--
-- Name: ix_refresh_token_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_refresh_token_user_id ON public.refresh_token USING btree (user_id);


--
-- Name: ix_report_status_history_report_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_report_status_history_report_id ON public.report_status_history USING btree (report_id);


--
-- Name: ix_revoked_access_token_expires_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_revoked_access_token_expires_at ON public.revoked_access_token USING btree (expires_at);


--
-- Name: ix_tutor_availability_rule_tutor_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_tutor_availability_rule_tutor_user_id ON public.tutor_availability_rule USING btree (tutor_user_id);


--
-- Name: ix_tutor_embedding_tutor_profile_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_tutor_embedding_tutor_profile_id ON public.tutor_embedding USING btree (tutor_profile_id);


--
-- Name: ix_tutor_unavailable_date_tutor_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_tutor_unavailable_date_tutor_user_id ON public.tutor_unavailable_date USING btree (tutor_user_id);


--
-- Name: ix_tutoring_session_booking_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_tutoring_session_booking_id ON public.tutoring_session USING btree (booking_id);


--
-- Name: ix_tutoring_session_pair; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_tutoring_session_pair ON public.tutoring_session USING btree (student_id, tutor_user_id, status);


--
-- Name: ix_user_block_blocked_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_user_block_blocked_id ON public.user_block USING btree (blocked_id);


--
-- Name: ix_user_block_blocker_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_user_block_blocker_id ON public.user_block USING btree (blocker_id);


--
-- Name: ix_user_report_category; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_user_report_category ON public.user_report USING btree (category);


--
-- Name: ix_user_report_created_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_user_report_created_at ON public.user_report USING btree (created_at);


--
-- Name: ix_user_report_is_child_safety; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_user_report_is_child_safety ON public.user_report USING btree (is_child_safety);


--
-- Name: ix_user_report_reported_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_user_report_reported_user_id ON public.user_report USING btree (reported_user_id);


--
-- Name: ix_user_report_reporter_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_user_report_reporter_id ON public.user_report USING btree (reporter_id);


--
-- Name: ix_user_report_severity; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_user_report_severity ON public.user_report USING btree (severity);


--
-- Name: ix_user_report_severity_rank; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_user_report_severity_rank ON public.user_report USING btree (severity_rank);


--
-- Name: ix_user_report_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_user_report_status ON public.user_report USING btree (status);


--
-- Name: uq_booking_payment_token; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_booking_payment_token ON public.booking USING btree (payment_token);


--
-- Name: uq_booking_reference; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_booking_reference ON public.booking USING btree (reference);


--
-- Name: uq_booking_tutor_active_start; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_booking_tutor_active_start ON public.booking USING btree (tutor_id, start_at) WHERE ((status)::text = ANY (ARRAY[('pending'::character varying)::text, ('confirmed'::character varying)::text]));


--
-- Name: account_sanction account_sanction_created_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.account_sanction
    ADD CONSTRAINT account_sanction_created_by_fkey FOREIGN KEY (created_by) REFERENCES public."user"(id) ON DELETE SET NULL;


--
-- Name: account_sanction account_sanction_report_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.account_sanction
    ADD CONSTRAINT account_sanction_report_id_fkey FOREIGN KEY (report_id) REFERENCES public.user_report(id) ON DELETE SET NULL;


--
-- Name: account_sanction account_sanction_revoked_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.account_sanction
    ADD CONSTRAINT account_sanction_revoked_by_fkey FOREIGN KEY (revoked_by) REFERENCES public."user"(id) ON DELETE SET NULL;


--
-- Name: account_sanction account_sanction_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.account_sanction
    ADD CONSTRAINT account_sanction_user_id_fkey FOREIGN KEY (user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: admin_audit_log admin_audit_log_admin_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.admin_audit_log
    ADD CONSTRAINT admin_audit_log_admin_id_fkey FOREIGN KEY (admin_id) REFERENCES public."user"(id) ON DELETE SET NULL;


--
-- Name: admin_audit_log admin_audit_log_report_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.admin_audit_log
    ADD CONSTRAINT admin_audit_log_report_id_fkey FOREIGN KEY (report_id) REFERENCES public.user_report(id) ON DELETE SET NULL;


--
-- Name: admin_audit_log admin_audit_log_target_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.admin_audit_log
    ADD CONSTRAINT admin_audit_log_target_user_id_fkey FOREIGN KEY (target_user_id) REFERENCES public."user"(id) ON DELETE SET NULL;


--
-- Name: app_notification app_notification_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.app_notification
    ADD CONSTRAINT app_notification_user_id_fkey FOREIGN KEY (user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: assignment assignment_course_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assignment
    ADD CONSTRAINT assignment_course_id_fkey FOREIGN KEY (course_id) REFERENCES public.course(id) ON DELETE CASCADE;


--
-- Name: assignment_submission assignment_submission_assignment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assignment_submission
    ADD CONSTRAINT assignment_submission_assignment_id_fkey FOREIGN KEY (assignment_id) REFERENCES public.assignment(id) ON DELETE CASCADE;


--
-- Name: assignment_submission assignment_submission_student_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assignment_submission
    ADD CONSTRAINT assignment_submission_student_id_fkey FOREIGN KEY (student_id) REFERENCES public."user"(id);


--
-- Name: assignment assignment_tutor_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assignment
    ADD CONSTRAINT assignment_tutor_id_fkey FOREIGN KEY (tutor_id) REFERENCES public.tutor_profile(id);


--
-- Name: booking booking_student_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.booking
    ADD CONSTRAINT booking_student_id_fkey FOREIGN KEY (student_id) REFERENCES public."user"(id);


--
-- Name: booking booking_tutor_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.booking
    ADD CONSTRAINT booking_tutor_id_fkey FOREIGN KEY (tutor_id) REFERENCES public."user"(id);


--
-- Name: call_session call_session_callee_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.call_session
    ADD CONSTRAINT call_session_callee_id_fkey FOREIGN KEY (callee_id) REFERENCES public."user"(id);


--
-- Name: call_session call_session_caller_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.call_session
    ADD CONSTRAINT call_session_caller_id_fkey FOREIGN KEY (caller_id) REFERENCES public."user"(id);


--
-- Name: chat_conversation chat_conversation_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.chat_conversation
    ADD CONSTRAINT chat_conversation_user_id_fkey FOREIGN KEY (user_id) REFERENCES public."user"(id);


--
-- Name: chat_message chat_message_conversation_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.chat_message
    ADD CONSTRAINT chat_message_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES public.chat_conversation(id) ON DELETE CASCADE;


--
-- Name: conversation conversation_participant1_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.conversation
    ADD CONSTRAINT conversation_participant1_id_fkey FOREIGN KEY (participant1_id) REFERENCES public."user"(id);


--
-- Name: conversation conversation_participant2_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.conversation
    ADD CONSTRAINT conversation_participant2_id_fkey FOREIGN KEY (participant2_id) REFERENCES public."user"(id);


--
-- Name: course_material course_material_course_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.course_material
    ADD CONSTRAINT course_material_course_id_fkey FOREIGN KEY (course_id) REFERENCES public.course(id) ON DELETE CASCADE;


--
-- Name: course_material course_material_section_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.course_material
    ADD CONSTRAINT course_material_section_id_fkey FOREIGN KEY (section_id) REFERENCES public.course_section(id) ON DELETE CASCADE;


--
-- Name: course_section course_section_course_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.course_section
    ADD CONSTRAINT course_section_course_id_fkey FOREIGN KEY (course_id) REFERENCES public.course(id) ON DELETE CASCADE;


--
-- Name: course course_tutor_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.course
    ADD CONSTRAINT course_tutor_id_fkey FOREIGN KEY (tutor_id) REFERENCES public.tutor_profile(id);


--
-- Name: enrollment enrollment_course_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.enrollment
    ADD CONSTRAINT enrollment_course_id_fkey FOREIGN KEY (course_id) REFERENCES public.course(id) ON DELETE CASCADE;


--
-- Name: enrollment enrollment_student_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.enrollment
    ADD CONSTRAINT enrollment_student_id_fkey FOREIGN KEY (student_id) REFERENCES public."user"(id);


--
-- Name: fcm_token fcm_token_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fcm_token
    ADD CONSTRAINT fcm_token_user_id_fkey FOREIGN KEY (user_id) REFERENCES public."user"(id);


--
-- Name: booking fk_booking_cancelled_by; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.booking
    ADD CONSTRAINT fk_booking_cancelled_by FOREIGN KEY (cancelled_by) REFERENCES public."user"(id) ON DELETE SET NULL;


--
-- Name: booking fk_booking_tutor_profile; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.booking
    ADD CONSTRAINT fk_booking_tutor_profile FOREIGN KEY (tutor_profile_id) REFERENCES public.tutor_profile(id) ON DELETE SET NULL;


--
-- Name: message message_conversation_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.message
    ADD CONSTRAINT message_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES public.conversation(id);


--
-- Name: message message_sender_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.message
    ADD CONSTRAINT message_sender_id_fkey FOREIGN KEY (sender_id) REFERENCES public."user"(id);


--
-- Name: moderation_result moderation_result_conversation_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.moderation_result
    ADD CONSTRAINT moderation_result_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES public.conversation(id) ON DELETE SET NULL;


--
-- Name: moderation_result moderation_result_message_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.moderation_result
    ADD CONSTRAINT moderation_result_message_id_fkey FOREIGN KEY (message_id) REFERENCES public.message(id) ON DELETE CASCADE;


--
-- Name: moderation_result moderation_result_sender_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.moderation_result
    ADD CONSTRAINT moderation_result_sender_id_fkey FOREIGN KEY (sender_id) REFERENCES public."user"(id) ON DELETE SET NULL;


--
-- Name: offline_download offline_download_course_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.offline_download
    ADD CONSTRAINT offline_download_course_id_fkey FOREIGN KEY (course_id) REFERENCES public.course(id) ON DELETE CASCADE;


--
-- Name: offline_download offline_download_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.offline_download
    ADD CONSTRAINT offline_download_user_id_fkey FOREIGN KEY (user_id) REFERENCES public."user"(id);


--
-- Name: recommendation_feedback recommendation_feedback_recommendation_log_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recommendation_feedback
    ADD CONSTRAINT recommendation_feedback_recommendation_log_id_fkey FOREIGN KEY (recommendation_log_id) REFERENCES public.recommendation_log(id) ON DELETE SET NULL;


--
-- Name: recommendation_feedback recommendation_feedback_student_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recommendation_feedback
    ADD CONSTRAINT recommendation_feedback_student_user_id_fkey FOREIGN KEY (student_user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: recommendation_feedback recommendation_feedback_tutor_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recommendation_feedback
    ADD CONSTRAINT recommendation_feedback_tutor_user_id_fkey FOREIGN KEY (tutor_user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: recommendation_log recommendation_log_student_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recommendation_log
    ADD CONSTRAINT recommendation_log_student_user_id_fkey FOREIGN KEY (student_user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: refresh_token refresh_token_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.refresh_token
    ADD CONSTRAINT refresh_token_user_id_fkey FOREIGN KEY (user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: report_status_history report_status_history_changed_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.report_status_history
    ADD CONSTRAINT report_status_history_changed_by_fkey FOREIGN KEY (changed_by) REFERENCES public."user"(id) ON DELETE SET NULL;


--
-- Name: report_status_history report_status_history_report_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.report_status_history
    ADD CONSTRAINT report_status_history_report_id_fkey FOREIGN KEY (report_id) REFERENCES public.user_report(id) ON DELETE CASCADE;


--
-- Name: student_profile student_profile_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.student_profile
    ADD CONSTRAINT student_profile_user_id_fkey FOREIGN KEY (user_id) REFERENCES public."user"(id);


--
-- Name: tutor_availability_rule tutor_availability_rule_tutor_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tutor_availability_rule
    ADD CONSTRAINT tutor_availability_rule_tutor_user_id_fkey FOREIGN KEY (tutor_user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: tutor_embedding tutor_embedding_tutor_profile_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tutor_embedding
    ADD CONSTRAINT tutor_embedding_tutor_profile_id_fkey FOREIGN KEY (tutor_profile_id) REFERENCES public.tutor_profile(id) ON DELETE CASCADE;


--
-- Name: tutor_profile tutor_profile_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tutor_profile
    ADD CONSTRAINT tutor_profile_user_id_fkey FOREIGN KEY (user_id) REFERENCES public."user"(id);


--
-- Name: tutor_unavailable_date tutor_unavailable_date_tutor_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tutor_unavailable_date
    ADD CONSTRAINT tutor_unavailable_date_tutor_user_id_fkey FOREIGN KEY (tutor_user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: tutoring_session tutoring_session_booking_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tutoring_session
    ADD CONSTRAINT tutoring_session_booking_id_fkey FOREIGN KEY (booking_id) REFERENCES public.booking(id) ON DELETE SET NULL;


--
-- Name: tutoring_session tutoring_session_conversation_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tutoring_session
    ADD CONSTRAINT tutoring_session_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES public.conversation(id);


--
-- Name: tutoring_session tutoring_session_reopened_by_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tutoring_session
    ADD CONSTRAINT tutoring_session_reopened_by_fkey FOREIGN KEY (reopened_by) REFERENCES public."user"(id);


--
-- Name: tutoring_session tutoring_session_student_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tutoring_session
    ADD CONSTRAINT tutoring_session_student_id_fkey FOREIGN KEY (student_id) REFERENCES public."user"(id);


--
-- Name: tutoring_session tutoring_session_tutor_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tutoring_session
    ADD CONSTRAINT tutoring_session_tutor_user_id_fkey FOREIGN KEY (tutor_user_id) REFERENCES public."user"(id);


--
-- Name: user_block user_block_blocked_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_block
    ADD CONSTRAINT user_block_blocked_id_fkey FOREIGN KEY (blocked_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: user_block user_block_blocker_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_block
    ADD CONSTRAINT user_block_blocker_id_fkey FOREIGN KEY (blocker_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: user_report user_report_conversation_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_report
    ADD CONSTRAINT user_report_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES public.conversation(id) ON DELETE SET NULL;


--
-- Name: user_report user_report_message_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_report
    ADD CONSTRAINT user_report_message_id_fkey FOREIGN KEY (message_id) REFERENCES public.message(id) ON DELETE SET NULL;


--
-- Name: user_report user_report_moderation_result_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_report
    ADD CONSTRAINT user_report_moderation_result_id_fkey FOREIGN KEY (moderation_result_id) REFERENCES public.moderation_result(id) ON DELETE SET NULL;


--
-- Name: user_report user_report_reported_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_report
    ADD CONSTRAINT user_report_reported_user_id_fkey FOREIGN KEY (reported_user_id) REFERENCES public."user"(id) ON DELETE SET NULL;


--
-- Name: user_report user_report_reporter_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_report
    ADD CONSTRAINT user_report_reporter_id_fkey FOREIGN KEY (reporter_id) REFERENCES public."user"(id) ON DELETE SET NULL;


--
-- Name: account_sanction; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.account_sanction ENABLE ROW LEVEL SECURITY;

--
-- Name: admin_audit_log; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.admin_audit_log ENABLE ROW LEVEL SECURITY;

--
-- Name: alembic_version; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.alembic_version ENABLE ROW LEVEL SECURITY;

--
-- Name: app_notification; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.app_notification ENABLE ROW LEVEL SECURITY;

--
-- Name: assignment; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.assignment ENABLE ROW LEVEL SECURITY;

--
-- Name: assignment_submission; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.assignment_submission ENABLE ROW LEVEL SECURITY;

--
-- Name: booking; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.booking ENABLE ROW LEVEL SECURITY;

--
-- Name: call_session; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.call_session ENABLE ROW LEVEL SECURITY;

--
-- Name: chat_conversation; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.chat_conversation ENABLE ROW LEVEL SECURITY;

--
-- Name: chat_message; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.chat_message ENABLE ROW LEVEL SECURITY;

--
-- Name: conversation; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.conversation ENABLE ROW LEVEL SECURITY;

--
-- Name: course; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.course ENABLE ROW LEVEL SECURITY;

--
-- Name: course_material; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.course_material ENABLE ROW LEVEL SECURITY;

--
-- Name: course_section; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.course_section ENABLE ROW LEVEL SECURITY;

--
-- Name: enrollment; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.enrollment ENABLE ROW LEVEL SECURITY;

--
-- Name: fcm_token; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.fcm_token ENABLE ROW LEVEL SECURITY;

--
-- Name: message; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.message ENABLE ROW LEVEL SECURITY;

--
-- Name: moderation_result; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.moderation_result ENABLE ROW LEVEL SECURITY;

--
-- Name: offline_download; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.offline_download ENABLE ROW LEVEL SECURITY;

--
-- Name: recommendation_feedback; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.recommendation_feedback ENABLE ROW LEVEL SECURITY;

--
-- Name: recommendation_log; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.recommendation_log ENABLE ROW LEVEL SECURITY;

--
-- Name: refresh_token; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.refresh_token ENABLE ROW LEVEL SECURITY;

--
-- Name: report_status_history; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.report_status_history ENABLE ROW LEVEL SECURITY;

--
-- Name: revoked_access_token; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.revoked_access_token ENABLE ROW LEVEL SECURITY;

--
-- Name: student_profile; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.student_profile ENABLE ROW LEVEL SECURITY;

--
-- Name: tutor_availability_rule; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.tutor_availability_rule ENABLE ROW LEVEL SECURITY;

--
-- Name: tutor_embedding; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.tutor_embedding ENABLE ROW LEVEL SECURITY;

--
-- Name: tutor_profile; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.tutor_profile ENABLE ROW LEVEL SECURITY;

--
-- Name: tutor_unavailable_date; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.tutor_unavailable_date ENABLE ROW LEVEL SECURITY;

--
-- Name: tutoring_session; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.tutoring_session ENABLE ROW LEVEL SECURITY;

--
-- Name: user; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public."user" ENABLE ROW LEVEL SECURITY;

--
-- Name: user_block; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.user_block ENABLE ROW LEVEL SECURITY;

--
-- Name: user_report; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.user_report ENABLE ROW LEVEL SECURITY;

--
-- Name: SCHEMA public; Type: ACL; Schema: -; Owner: -
--

GRANT USAGE ON SCHEMA public TO postgres;
GRANT USAGE ON SCHEMA public TO anon;
GRANT USAGE ON SCHEMA public TO authenticated;
GRANT USAGE ON SCHEMA public TO service_role;


--
-- Name: FUNCTION rls_auto_enable(); Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON FUNCTION public.rls_auto_enable() TO anon;
GRANT ALL ON FUNCTION public.rls_auto_enable() TO authenticated;
GRANT ALL ON FUNCTION public.rls_auto_enable() TO service_role;


--
-- Name: TABLE account_sanction; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.account_sanction TO anon;
GRANT ALL ON TABLE public.account_sanction TO authenticated;
GRANT ALL ON TABLE public.account_sanction TO service_role;


--
-- Name: SEQUENCE account_sanction_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.account_sanction_id_seq TO anon;
GRANT ALL ON SEQUENCE public.account_sanction_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.account_sanction_id_seq TO service_role;


--
-- Name: TABLE admin_audit_log; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.admin_audit_log TO anon;
GRANT ALL ON TABLE public.admin_audit_log TO authenticated;
GRANT ALL ON TABLE public.admin_audit_log TO service_role;


--
-- Name: SEQUENCE admin_audit_log_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.admin_audit_log_id_seq TO anon;
GRANT ALL ON SEQUENCE public.admin_audit_log_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.admin_audit_log_id_seq TO service_role;


--
-- Name: TABLE alembic_version; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.alembic_version TO anon;
GRANT ALL ON TABLE public.alembic_version TO authenticated;
GRANT ALL ON TABLE public.alembic_version TO service_role;


--
-- Name: TABLE app_notification; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.app_notification TO anon;
GRANT ALL ON TABLE public.app_notification TO authenticated;
GRANT ALL ON TABLE public.app_notification TO service_role;


--
-- Name: SEQUENCE app_notification_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.app_notification_id_seq TO anon;
GRANT ALL ON SEQUENCE public.app_notification_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.app_notification_id_seq TO service_role;


--
-- Name: TABLE assignment; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.assignment TO anon;
GRANT ALL ON TABLE public.assignment TO authenticated;
GRANT ALL ON TABLE public.assignment TO service_role;


--
-- Name: SEQUENCE assignment_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.assignment_id_seq TO anon;
GRANT ALL ON SEQUENCE public.assignment_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.assignment_id_seq TO service_role;


--
-- Name: TABLE assignment_submission; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.assignment_submission TO anon;
GRANT ALL ON TABLE public.assignment_submission TO authenticated;
GRANT ALL ON TABLE public.assignment_submission TO service_role;


--
-- Name: SEQUENCE assignment_submission_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.assignment_submission_id_seq TO anon;
GRANT ALL ON SEQUENCE public.assignment_submission_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.assignment_submission_id_seq TO service_role;


--
-- Name: TABLE booking; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.booking TO anon;
GRANT ALL ON TABLE public.booking TO authenticated;
GRANT ALL ON TABLE public.booking TO service_role;


--
-- Name: SEQUENCE booking_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.booking_id_seq TO anon;
GRANT ALL ON SEQUENCE public.booking_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.booking_id_seq TO service_role;


--
-- Name: TABLE call_session; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.call_session TO anon;
GRANT ALL ON TABLE public.call_session TO authenticated;
GRANT ALL ON TABLE public.call_session TO service_role;


--
-- Name: TABLE chat_conversation; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.chat_conversation TO anon;
GRANT ALL ON TABLE public.chat_conversation TO authenticated;
GRANT ALL ON TABLE public.chat_conversation TO service_role;


--
-- Name: SEQUENCE chat_conversation_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.chat_conversation_id_seq TO anon;
GRANT ALL ON SEQUENCE public.chat_conversation_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.chat_conversation_id_seq TO service_role;


--
-- Name: TABLE chat_message; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.chat_message TO anon;
GRANT ALL ON TABLE public.chat_message TO authenticated;
GRANT ALL ON TABLE public.chat_message TO service_role;


--
-- Name: SEQUENCE chat_message_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.chat_message_id_seq TO anon;
GRANT ALL ON SEQUENCE public.chat_message_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.chat_message_id_seq TO service_role;


--
-- Name: TABLE conversation; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.conversation TO anon;
GRANT ALL ON TABLE public.conversation TO authenticated;
GRANT ALL ON TABLE public.conversation TO service_role;


--
-- Name: SEQUENCE conversation_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.conversation_id_seq TO anon;
GRANT ALL ON SEQUENCE public.conversation_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.conversation_id_seq TO service_role;


--
-- Name: TABLE course; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.course TO anon;
GRANT ALL ON TABLE public.course TO authenticated;
GRANT ALL ON TABLE public.course TO service_role;


--
-- Name: SEQUENCE course_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.course_id_seq TO anon;
GRANT ALL ON SEQUENCE public.course_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.course_id_seq TO service_role;


--
-- Name: TABLE course_material; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.course_material TO anon;
GRANT ALL ON TABLE public.course_material TO authenticated;
GRANT ALL ON TABLE public.course_material TO service_role;


--
-- Name: SEQUENCE course_material_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.course_material_id_seq TO anon;
GRANT ALL ON SEQUENCE public.course_material_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.course_material_id_seq TO service_role;


--
-- Name: TABLE course_section; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.course_section TO anon;
GRANT ALL ON TABLE public.course_section TO authenticated;
GRANT ALL ON TABLE public.course_section TO service_role;


--
-- Name: SEQUENCE course_section_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.course_section_id_seq TO anon;
GRANT ALL ON SEQUENCE public.course_section_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.course_section_id_seq TO service_role;


--
-- Name: TABLE enrollment; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.enrollment TO anon;
GRANT ALL ON TABLE public.enrollment TO authenticated;
GRANT ALL ON TABLE public.enrollment TO service_role;


--
-- Name: SEQUENCE enrollment_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.enrollment_id_seq TO anon;
GRANT ALL ON SEQUENCE public.enrollment_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.enrollment_id_seq TO service_role;


--
-- Name: TABLE fcm_token; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.fcm_token TO anon;
GRANT ALL ON TABLE public.fcm_token TO authenticated;
GRANT ALL ON TABLE public.fcm_token TO service_role;


--
-- Name: SEQUENCE fcm_token_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.fcm_token_id_seq TO anon;
GRANT ALL ON SEQUENCE public.fcm_token_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.fcm_token_id_seq TO service_role;


--
-- Name: TABLE message; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.message TO anon;
GRANT ALL ON TABLE public.message TO authenticated;
GRANT ALL ON TABLE public.message TO service_role;


--
-- Name: SEQUENCE message_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.message_id_seq TO anon;
GRANT ALL ON SEQUENCE public.message_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.message_id_seq TO service_role;


--
-- Name: TABLE moderation_result; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.moderation_result TO anon;
GRANT ALL ON TABLE public.moderation_result TO authenticated;
GRANT ALL ON TABLE public.moderation_result TO service_role;


--
-- Name: SEQUENCE moderation_result_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.moderation_result_id_seq TO anon;
GRANT ALL ON SEQUENCE public.moderation_result_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.moderation_result_id_seq TO service_role;


--
-- Name: TABLE offline_download; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.offline_download TO anon;
GRANT ALL ON TABLE public.offline_download TO authenticated;
GRANT ALL ON TABLE public.offline_download TO service_role;


--
-- Name: SEQUENCE offline_download_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.offline_download_id_seq TO anon;
GRANT ALL ON SEQUENCE public.offline_download_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.offline_download_id_seq TO service_role;


--
-- Name: TABLE recommendation_feedback; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.recommendation_feedback TO anon;
GRANT ALL ON TABLE public.recommendation_feedback TO authenticated;
GRANT ALL ON TABLE public.recommendation_feedback TO service_role;


--
-- Name: SEQUENCE recommendation_feedback_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.recommendation_feedback_id_seq TO anon;
GRANT ALL ON SEQUENCE public.recommendation_feedback_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.recommendation_feedback_id_seq TO service_role;


--
-- Name: TABLE recommendation_log; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.recommendation_log TO anon;
GRANT ALL ON TABLE public.recommendation_log TO authenticated;
GRANT ALL ON TABLE public.recommendation_log TO service_role;


--
-- Name: SEQUENCE recommendation_log_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.recommendation_log_id_seq TO anon;
GRANT ALL ON SEQUENCE public.recommendation_log_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.recommendation_log_id_seq TO service_role;


--
-- Name: TABLE refresh_token; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.refresh_token TO anon;
GRANT ALL ON TABLE public.refresh_token TO authenticated;
GRANT ALL ON TABLE public.refresh_token TO service_role;


--
-- Name: SEQUENCE refresh_token_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.refresh_token_id_seq TO anon;
GRANT ALL ON SEQUENCE public.refresh_token_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.refresh_token_id_seq TO service_role;


--
-- Name: TABLE report_status_history; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.report_status_history TO anon;
GRANT ALL ON TABLE public.report_status_history TO authenticated;
GRANT ALL ON TABLE public.report_status_history TO service_role;


--
-- Name: SEQUENCE report_status_history_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.report_status_history_id_seq TO anon;
GRANT ALL ON SEQUENCE public.report_status_history_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.report_status_history_id_seq TO service_role;


--
-- Name: TABLE revoked_access_token; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.revoked_access_token TO anon;
GRANT ALL ON TABLE public.revoked_access_token TO authenticated;
GRANT ALL ON TABLE public.revoked_access_token TO service_role;


--
-- Name: SEQUENCE revoked_access_token_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.revoked_access_token_id_seq TO anon;
GRANT ALL ON SEQUENCE public.revoked_access_token_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.revoked_access_token_id_seq TO service_role;


--
-- Name: TABLE student_profile; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.student_profile TO anon;
GRANT ALL ON TABLE public.student_profile TO authenticated;
GRANT ALL ON TABLE public.student_profile TO service_role;


--
-- Name: SEQUENCE student_profile_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.student_profile_id_seq TO anon;
GRANT ALL ON SEQUENCE public.student_profile_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.student_profile_id_seq TO service_role;


--
-- Name: TABLE tutor_availability_rule; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.tutor_availability_rule TO anon;
GRANT ALL ON TABLE public.tutor_availability_rule TO authenticated;
GRANT ALL ON TABLE public.tutor_availability_rule TO service_role;


--
-- Name: SEQUENCE tutor_availability_rule_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.tutor_availability_rule_id_seq TO anon;
GRANT ALL ON SEQUENCE public.tutor_availability_rule_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.tutor_availability_rule_id_seq TO service_role;


--
-- Name: TABLE tutor_embedding; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.tutor_embedding TO anon;
GRANT ALL ON TABLE public.tutor_embedding TO authenticated;
GRANT ALL ON TABLE public.tutor_embedding TO service_role;


--
-- Name: SEQUENCE tutor_embedding_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.tutor_embedding_id_seq TO anon;
GRANT ALL ON SEQUENCE public.tutor_embedding_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.tutor_embedding_id_seq TO service_role;


--
-- Name: TABLE tutor_profile; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.tutor_profile TO anon;
GRANT ALL ON TABLE public.tutor_profile TO authenticated;
GRANT ALL ON TABLE public.tutor_profile TO service_role;


--
-- Name: SEQUENCE tutor_profile_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.tutor_profile_id_seq TO anon;
GRANT ALL ON SEQUENCE public.tutor_profile_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.tutor_profile_id_seq TO service_role;


--
-- Name: TABLE tutor_unavailable_date; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.tutor_unavailable_date TO anon;
GRANT ALL ON TABLE public.tutor_unavailable_date TO authenticated;
GRANT ALL ON TABLE public.tutor_unavailable_date TO service_role;


--
-- Name: SEQUENCE tutor_unavailable_date_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.tutor_unavailable_date_id_seq TO anon;
GRANT ALL ON SEQUENCE public.tutor_unavailable_date_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.tutor_unavailable_date_id_seq TO service_role;


--
-- Name: TABLE tutoring_session; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.tutoring_session TO anon;
GRANT ALL ON TABLE public.tutoring_session TO authenticated;
GRANT ALL ON TABLE public.tutoring_session TO service_role;


--
-- Name: SEQUENCE tutoring_session_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.tutoring_session_id_seq TO anon;
GRANT ALL ON SEQUENCE public.tutoring_session_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.tutoring_session_id_seq TO service_role;


--
-- Name: TABLE "user"; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public."user" TO anon;
GRANT ALL ON TABLE public."user" TO authenticated;
GRANT ALL ON TABLE public."user" TO service_role;


--
-- Name: TABLE user_block; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.user_block TO anon;
GRANT ALL ON TABLE public.user_block TO authenticated;
GRANT ALL ON TABLE public.user_block TO service_role;


--
-- Name: SEQUENCE user_block_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.user_block_id_seq TO anon;
GRANT ALL ON SEQUENCE public.user_block_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.user_block_id_seq TO service_role;


--
-- Name: SEQUENCE user_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.user_id_seq TO anon;
GRANT ALL ON SEQUENCE public.user_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.user_id_seq TO service_role;


--
-- Name: TABLE user_report; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON TABLE public.user_report TO anon;
GRANT ALL ON TABLE public.user_report TO authenticated;
GRANT ALL ON TABLE public.user_report TO service_role;


--
-- Name: SEQUENCE user_report_id_seq; Type: ACL; Schema: public; Owner: -
--

GRANT ALL ON SEQUENCE public.user_report_id_seq TO anon;
GRANT ALL ON SEQUENCE public.user_report_id_seq TO authenticated;
GRANT ALL ON SEQUENCE public.user_report_id_seq TO service_role;


--
-- Name: DEFAULT PRIVILEGES FOR SEQUENCES; Type: DEFAULT ACL; Schema: public; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON SEQUENCES TO postgres;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON SEQUENCES TO anon;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON SEQUENCES TO authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON SEQUENCES TO service_role;


--
-- Name: DEFAULT PRIVILEGES FOR SEQUENCES; Type: DEFAULT ACL; Schema: public; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON SEQUENCES TO postgres;
ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON SEQUENCES TO anon;
ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON SEQUENCES TO authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON SEQUENCES TO service_role;


--
-- Name: DEFAULT PRIVILEGES FOR FUNCTIONS; Type: DEFAULT ACL; Schema: public; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON FUNCTIONS TO postgres;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON FUNCTIONS TO anon;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON FUNCTIONS TO authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON FUNCTIONS TO service_role;


--
-- Name: DEFAULT PRIVILEGES FOR FUNCTIONS; Type: DEFAULT ACL; Schema: public; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON FUNCTIONS TO postgres;
ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON FUNCTIONS TO anon;
ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON FUNCTIONS TO authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON FUNCTIONS TO service_role;


--
-- Name: DEFAULT PRIVILEGES FOR TABLES; Type: DEFAULT ACL; Schema: public; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON TABLES TO postgres;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON TABLES TO anon;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON TABLES TO authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT ALL ON TABLES TO service_role;


--
-- Name: DEFAULT PRIVILEGES FOR TABLES; Type: DEFAULT ACL; Schema: public; Owner: -
--

ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON TABLES TO postgres;
ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON TABLES TO anon;
ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON TABLES TO authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin IN SCHEMA public GRANT ALL ON TABLES TO service_role;


--
-- PostgreSQL database dump complete
--

\unrestrict C0YMudj3GHRE8QmIt7gfr1jmkw19P4VGGU20e2SfIiYFZ8JcMF7anjCvQerwG9d


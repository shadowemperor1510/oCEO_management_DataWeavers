-- oCEO Management System - database SCHEMA ONLY (no data).
-- Generated from oCEO_v6.sql. Safe to re-run: it never drops or overwrites existing tables.
-- Demo data is loaded separately with main_project/seed_demo_data.py (never on the live site).
CREATE DATABASE  IF NOT EXISTS `oceo_management` /*!40100 DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci */ /*!80016 DEFAULT ENCRYPTION='N' */;
USE `oceo_management`;
-- MySQL dump 10.13  Distrib 8.0.34, for Win64 (x86_64)
--
-- Host: 127.0.0.1    Database: oceo_management
-- ------------------------------------------------------
-- Server version	8.0.35

/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_CHARACTER_SET_RESULTS=@@CHARACTER_SET_RESULTS */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!50503 SET NAMES utf8 */;
/*!40103 SET @OLD_TIME_ZONE=@@TIME_ZONE */;
/*!40103 SET TIME_ZONE='+00:00' */;
/*!40014 SET @OLD_UNIQUE_CHECKS=@@UNIQUE_CHECKS, UNIQUE_CHECKS=0 */;
/*!40014 SET @OLD_FOREIGN_KEY_CHECKS=@@FOREIGN_KEY_CHECKS, FOREIGN_KEY_CHECKS=0 */;
/*!40101 SET @OLD_SQL_MODE=@@SQL_MODE, SQL_MODE='NO_AUTO_VALUE_ON_ZERO' */;
/*!40111 SET @OLD_SQL_NOTES=@@SQL_NOTES, SQL_NOTES=0 */;

--
-- Table structure for table `adh`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE IF NOT EXISTS `adh` (
  `job_id` int NOT NULL,
  `course_id` varchar(5) DEFAULT NULL,
  `course_name` varchar(45) NOT NULL,
  PRIMARY KEY (`job_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `application_status`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE IF NOT EXISTS `application_status` (
  `application_id` int NOT NULL,
  `faculty_approved` tinyint(1) NOT NULL,
  `oceo_coordinator_approved` tinyint(1) NOT NULL,
  `SA_approved` tinyint(1) NOT NULL,
  `dean_approved` tinyint(1) NOT NULL,
  `statement_of_motivation` text,
  `roll_number` int NOT NULL,
  `job_id` int NOT NULL,
  `approval` enum('approved','rejected','pending') NOT NULL,
  PRIMARY KEY (`application_id`),
  KEY `fk_AS_roll_number` (`roll_number`),
  KEY `fk_AS_job_id` (`job_id`),
  KEY `idx_faculty_approved` (`faculty_approved`),
  KEY `idx_oceo_coordinator_approved` (`oceo_coordinator_approved`),
  KEY `idx_SA_approved` (`SA_approved`),
  KEY `idx_dean_approved` (`dean_approved`),
  CONSTRAINT `fk_AS_job_id` FOREIGN KEY (`job_id`) REFERENCES `job` (`job_id`),
  CONSTRAINT `fk_AS_roll_number` FOREIGN KEY (`roll_number`) REFERENCES `applied_student` (`roll_number`),
  CONSTRAINT `roll_number_chk_2` CHECK (((`roll_number` > 10000000) and (`roll_number` < 99999999)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `applied_student`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE IF NOT EXISTS `applied_student` (
  `roll_number` int NOT NULL,
  `first_name` varchar(45) NOT NULL,
  `middle_name` varchar(45) DEFAULT NULL,
  `last_name` varchar(45) DEFAULT NULL,
  `email_id` varchar(100) NOT NULL,
  `cpi` float DEFAULT NULL,
  `last_sem_spi` float DEFAULT NULL,
  `on_probation` tinyint(1) DEFAULT NULL,
  `person_img` blob,
  `person_img_caption` text,
  `password` varchar(255) NOT NULL,
  PRIMARY KEY (`roll_number`),
  UNIQUE KEY `email_id` (`email_id`),
  KEY `idx_applied_student_cpi` (`cpi`),
  CONSTRAINT `applied_student_chk_1` CHECK ((`cpi` > 0)),
  CONSTRAINT `applied_student_chk_10` CHECK (((`cpi` >= 0) and (`cpi` <= 11))),
  CONSTRAINT `applied_student_chk_11` CHECK (((`cpi` >= 0) and (`cpi` <= 11))),
  CONSTRAINT `applied_student_chk_12` CHECK (((`cpi` >= 0) and (`cpi` <= 11))),
  CONSTRAINT `applied_student_chk_13` CHECK (((`cpi` > 0) and (`cpi` < 11))),
  CONSTRAINT `applied_student_chk_14` CHECK (((`cpi` > 0) and (`cpi` < 11))),
  CONSTRAINT `applied_student_chk_2` CHECK (((`cpi` > 0) and (`cpi` < 11))),
  CONSTRAINT `applied_student_chk_3` CHECK (((`cpi` > 0) and (`cpi` < 11))),
  CONSTRAINT `applied_student_chk_4` CHECK (((`cpi` > 0) and (`cpi` < 11))),
  CONSTRAINT `applied_student_chk_5` CHECK (((`cpi` > 0) and (`cpi` < 11))),
  CONSTRAINT `applied_student_chk_6` CHECK (((`cpi` >= 0) and (`cpi` <= 11))),
  CONSTRAINT `applied_student_chk_7` CHECK (((`cpi` > 0) and (`cpi` < 11))),
  CONSTRAINT `applied_student_chk_8` CHECK (((`cpi` > 0) and (`cpi` < 11))),
  CONSTRAINT `applied_student_chk_9` CHECK (((`cpi` >= 0) and (`cpi` <= 11)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `applied_student_phone`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE IF NOT EXISTS `applied_student_phone` (
  `roll_number` bigint NOT NULL,
  `phone_number` bigint NOT NULL,
  PRIMARY KEY (`roll_number`,`phone_number`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `bank_details`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE IF NOT EXISTS `bank_details` (
  `account_number` bigint NOT NULL,
  `IFSC_code` varchar(40) DEFAULT NULL,
  `bank_name` varchar(100) NOT NULL,
  `roll_number` int NOT NULL,
  PRIMARY KEY (`account_number`),
  KEY `fk_bank_details_roll_number` (`roll_number`),
  CONSTRAINT `fk_bank_details_roll_number` FOREIGN KEY (`roll_number`) REFERENCES `applied_student` (`roll_number`),
  CONSTRAINT `bank_details_chk_1` CHECK ((char_length(`IFSC_code`) = 11)),
  CONSTRAINT `roll_number_chk` CHECK (((`roll_number` > 10000000) and (`roll_number` < 99999999))),
  CONSTRAINT `roll_number_chk_3` CHECK (((`roll_number` > 10000000) and (`roll_number` < 99999999)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `employed_students`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE IF NOT EXISTS `employed_students` (
  `job_id` int NOT NULL,
  `roll_number` int NOT NULL,
  `is_employed` tinyint(1) NOT NULL,
  PRIMARY KEY (`job_id`,`roll_number`),
  KEY `fk_roll_number` (`roll_number`),
  CONSTRAINT `employed_students_ibfk_1` FOREIGN KEY (`job_id`) REFERENCES `job` (`job_id`),
  CONSTRAINT `fk_roll_number` FOREIGN KEY (`roll_number`) REFERENCES `applied_student` (`roll_number`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `faculty`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE IF NOT EXISTS `faculty` (
  `faculty_id` int NOT NULL,
  `first_name` varchar(45) NOT NULL,
  `middle_name` varchar(45) DEFAULT NULL,
  `last_name` varchar(45) DEFAULT NULL,
  `dept_name` varchar(45) DEFAULT NULL,
  `email_id` varchar(100) DEFAULT NULL,
  `voip_id` int DEFAULT NULL,
  `password` varchar(255) DEFAULT NULL,
  PRIMARY KEY (`faculty_id`),
  UNIQUE KEY `email_id` (`email_id`),
  UNIQUE KEY `voip_id` (`voip_id`),
  KEY `idx_faculty_dept_name` (`dept_name`),
  KEY `idx_voip_id` (`voip_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `job`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE IF NOT EXISTS `job` (
  `job_id` int NOT NULL,
  `job_type` varchar(20) NOT NULL,
  `job_description` text NOT NULL,
  `min_qualifications` text,
  `job_criteria` varchar(45) DEFAULT NULL,
  `prerequisites` text,
  `additional_info` text,
  `pay_per_hour` int DEFAULT NULL,
  `no_of_positions` int DEFAULT NULL,
  `start_date` date DEFAULT NULL,
  `end_date` date DEFAULT NULL,
  `tenure` int DEFAULT NULL,
  `faculty_id` int NOT NULL,
  `is_available` enum('yes','no') DEFAULT NULL,
  `application_deadline` date DEFAULT NULL,
  PRIMARY KEY (`job_id`),
  KEY `fk_faculty_id_1` (`faculty_id`),
  KEY `idx_jobs_start_date` (`start_date`),
  KEY `idx_jobs_end_date` (`end_date` DESC),
  CONSTRAINT `fk_faculty_id_1` FOREIGN KEY (`faculty_id`) REFERENCES `faculty` (`faculty_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `mentees`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE IF NOT EXISTS `mentees` (
  `mentee_roll_number` int NOT NULL,
  `first_name` varchar(45) NOT NULL,
  `middle_name` varchar(45) DEFAULT NULL,
  `last_name` varchar(45) DEFAULT NULL,
  PRIMARY KEY (`mentee_roll_number`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `mentor_mentee`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE IF NOT EXISTS `mentor_mentee` (
  `mentee_roll_number` int NOT NULL,
  `roll_number` int DEFAULT NULL,
  `job_id` int DEFAULT NULL,
  PRIMARY KEY (`mentee_roll_number`),
  KEY `roll_number` (`roll_number`),
  KEY `job_id` (`job_id`),
  CONSTRAINT `mentor_mentee_ibfk_1` FOREIGN KEY (`mentee_roll_number`) REFERENCES `mentees` (`mentee_roll_number`),
  CONSTRAINT `mentor_mentee_ibfk_2` FOREIGN KEY (`roll_number`) REFERENCES `applied_student` (`roll_number`),
  CONSTRAINT `mentor_mentee_ibfk_3` FOREIGN KEY (`job_id`) REFERENCES `job` (`job_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `other`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE IF NOT EXISTS `other` (
  `email` varchar(50) NOT NULL,
  `user_type` enum('dean','oceo_coordinator','sa_js','admin') NOT NULL,
  `password` varchar(255) DEFAULT NULL,
  PRIMARY KEY (`email`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `others`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE IF NOT EXISTS `others` (
  `job_id` int NOT NULL,
  `role_name` varchar(45) DEFAULT (_cp850'Employee'),
  PRIMARY KEY (`job_id`),
  CONSTRAINT `others_ibfk_1` FOREIGN KEY (`job_id`) REFERENCES `job` (`job_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `sem_other_jobs`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE IF NOT EXISTS `sem_other_jobs` (
  `job_id` int NOT NULL,
  `job_type` varchar(20) NOT NULL,
  `job_description` text NOT NULL,
  `min_qualifications` text,
  `job_criteria` varchar(45) DEFAULT NULL,
  `prerequisites` text,
  `additional_info` text,
  `pay_per_hour` int DEFAULT NULL,
  `no_of_positions` int DEFAULT NULL,
  `start_date` date DEFAULT NULL,
  `end_date` date DEFAULT NULL,
  `tenure` int DEFAULT NULL,
  `faculty_id` int NOT NULL,
  `is_position_open` tinyint(1) NOT NULL,
  `is_available` enum('yes','no') DEFAULT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `subjects_under_pal`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE IF NOT EXISTS `subjects_under_pal` (
  `job_id` int NOT NULL,
  `subjects_to_teach` varchar(45) NOT NULL,
  PRIMARY KEY (`job_id`,`subjects_to_teach`),
  CONSTRAINT `subjects_under_pal_ibfk_1` FOREIGN KEY (`job_id`) REFERENCES `job` (`job_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
SET @saved_cs_client     = @@character_set_client;
/*!50503 SET character_set_client = utf8mb4 */;
SET character_set_client = @saved_cs_client;

--
-- Table structure for table `time_card`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE IF NOT EXISTS `time_card` (
  `job_id` int NOT NULL,
  `roll_number` int NOT NULL,
  `month` varchar(20) NOT NULL,
  `year` int DEFAULT NULL,
  `hours_worked` int NOT NULL,
  `work_description` text NOT NULL,
  `faculty_approval` enum('approved','rejected','pending') DEFAULT NULL,
  `payment_status` enum('done','pending') DEFAULT NULL,
  `oceo_coordinator_approval` enum('approved','pending','rejected') NOT NULL DEFAULT 'pending',
  PRIMARY KEY (`job_id`,`roll_number`,`month`),
  KEY `roll_number` (`roll_number`),
  KEY `idx_time_card_rollno` (`roll_number`),
  KEY `idx_time_card_month` (`month`),
  CONSTRAINT `time_card_ibfk_1` FOREIGN KEY (`job_id`) REFERENCES `job` (`job_id`),
  CONSTRAINT `time_card_ibfk_2` FOREIGN KEY (`roll_number`) REFERENCES `applied_student` (`roll_number`),
  CONSTRAINT `time_card_chk_1` CHECK ((`year` > 2008))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `transaction_status`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE IF NOT EXISTS `transaction_status` (
  `transaction_id` int NOT NULL,
  `is_payment_initiated` tinyint(1) NOT NULL,
  `is_payment_received` tinyint(1) NOT NULL,
  `time_of_payment` datetime DEFAULT NULL,
  `roll_number` int NOT NULL,
  `job_id` int NOT NULL,
  `month` varchar(25) DEFAULT NULL,
  PRIMARY KEY (`transaction_id`),
  KEY `fk_transaction_status_roll_number` (`roll_number`),
  KEY `fk_TS_job_id` (`job_id`),
  CONSTRAINT `fk_transaction_status_roll_number` FOREIGN KEY (`roll_number`) REFERENCES `applied_student` (`roll_number`),
  CONSTRAINT `fk_TS_job_id` FOREIGN KEY (`job_id`) REFERENCES `job` (`job_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Dumping events for database 'oceo_management'
--

--
-- Dumping routines for database 'oceo_management'
--

--
/*!40103 SET TIME_ZONE=@OLD_TIME_ZONE */;

/*!40101 SET SQL_MODE=@OLD_SQL_MODE */;
/*!40014 SET FOREIGN_KEY_CHECKS=@OLD_FOREIGN_KEY_CHECKS */;
/*!40014 SET UNIQUE_CHECKS=@OLD_UNIQUE_CHECKS */;
/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET CHARACTER_SET_RESULTS=@OLD_CHARACTER_SET_RESULTS */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
/*!40111 SET SQL_NOTES=@OLD_SQL_NOTES */;

-- Dump completed on 2024-04-15  1:12:49

#
# Copyright (C) 2026 The PitchBlack Recovery Project
#
# SPDX-License-Identifier: Apache-2.0
#

LOCAL_PATH := $(call my-dir)

ifeq ($(TARGET_DEVICE),tesla)
include $(call all-subdir-makefiles,$(LOCAL_PATH))
endif

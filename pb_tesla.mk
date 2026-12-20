#
# Copyright (C) 2026 The PitchBlack Recovery Project
#
# SPDX-License-Identifier: Apache-2.0
#

$(call inherit-product, $(SRC_TARGET_DIR)/product/core_64_bit_only.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/base.mk)

$(call inherit-product, device/motorola/tesla/device.mk)
$(call inherit-product, vendor/pb/config/common.mk)

PRODUCT_DEVICE := tesla
PRODUCT_NAME := pb_tesla
PRODUCT_BRAND := motorola
PRODUCT_MODEL := moto edge (2022)
PRODUCT_MANUFACTURER := motorola
PRODUCT_GMS_CLIENTID_BASE := android-motorola
